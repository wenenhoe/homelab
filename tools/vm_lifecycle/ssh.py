"""The ssh hop to a VM built for one run, over paramiko.

The host key is trusted on first use (`AutoAddPolicy`), the same rule as the other ssh calls in the repo
(docs/decisions/0104-which-client-library-each-external-service-uses/revision-001.md); the VM is new, so no key is known.
"""

from __future__ import annotations

import io
import logging
import os
import select
import shutil
import socket
import sys
import termios
import time
import tty
from collections.abc import Callable

import paramiko

from vm_lifecycle.provider import CommandResult, VmError

KEY_BITS = 3072
# Raised while a VM boots: a timeout, then a refused connection, then a failed authentication until the guest agent has installed the key.
LOG = logging.getLogger(__name__)
NOT_READY = (OSError, socket.timeout, EOFError, paramiko.SSHException)


def generate_key() -> paramiko.RSAKey:
    return paramiko.RSAKey.generate(KEY_BITS)


def public_line(key: paramiko.PKey, comment: str) -> str:
    return f"{key.get_name()} {key.get_base64()} {comment}"


def private_text(key: paramiko.RSAKey) -> str:
    buffer = io.StringIO()
    key.write_private_key(buffer)
    return buffer.getvalue()


def _connect(host: str, user: str, key: paramiko.PKey, connect_timeout: float) -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        host,
        username=user,
        pkey=key,
        timeout=connect_timeout,
        banner_timeout=connect_timeout,
        auth_timeout=connect_timeout,
        allow_agent=False,
        look_for_keys=False,
    )
    return client


def run(
    host: str,
    user: str,
    key: paramiko.PKey,
    command: str,
    connect_timeout: float = 15,
    command_timeout: float = 600,
    stdin: bytes | None = None,
) -> CommandResult:
    """Run `command` and return its status and output. `stdin`, when given, is written to it and closed, so a value reaches the VM in no argument."""
    client = _connect(host, user, key, connect_timeout)
    try:
        stdin_stream, stdout, stderr = client.exec_command(command, timeout=command_timeout)
        if stdin is not None:
            stdin_stream.write(stdin)
            stdin_stream.flush()
            stdin_stream.channel.shutdown_write()
        status = stdout.channel.recv_exit_status()
        return CommandResult(status, stdout.read().decode().strip(), stderr.read().decode().strip())
    finally:
        client.close()


def _wait_for_input(channel: paramiko.Channel, stdin_fd: int | None) -> tuple[bool, bool]:
    """Block until the channel has output, or the local input has a byte: (channel ready, input ready)."""
    watched = [channel] if stdin_fd is None else [channel, stdin_fd]
    ready, _, _ = select.select(watched, [], [])
    return channel in ready, stdin_fd is not None and stdin_fd in ready


def relay(
    channel: paramiko.Channel,
    stdin_fd: int,
    out: int,
    wait: Callable[[paramiko.Channel, int | None], tuple[bool, bool]] = _wait_for_input,
) -> int:
    """Copy the channel's output to `out` and the local input to the channel until the command ends; its exit status.

    A terminal on `stdin_fd` is put in raw mode for the duration, so a keystroke goes to the VM as typed, and restored after.
    """
    is_terminal = os.isatty(stdin_fd)
    saved = termios.tcgetattr(stdin_fd) if is_terminal else None
    reading_input = True
    try:
        if is_terminal:
            tty.setraw(stdin_fd)
        while True:
            channel_ready, input_ready = wait(channel, stdin_fd if reading_input else None)
            if channel_ready:
                data = channel.recv(4096)
                if not data:
                    break
                os.write(out, data)
            if input_ready:
                data = os.read(stdin_fd, 1024)
                if data:
                    channel.send(data)
                else:
                    reading_input = False
                    channel.shutdown_write()
        return channel.recv_exit_status()
    finally:
        if saved is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved)


def interactive(
    host: str, user: str, key: paramiko.PKey, command: str, connect_timeout: float = 15, stdin_fd: int | None = None, out_fd: int | None = None
) -> int:
    """Run `command` on a terminal of the VM, with this terminal's keyboard and screen, and return its exit status.

    The terminal's size is taken when it starts and not followed after.
    """
    client = _connect(host, user, key, connect_timeout)
    try:
        transport = client.get_transport()
        if transport is None:
            raise VmError(f"the connection to {host} closed before the command could start")
        channel = transport.open_session()
        size = shutil.get_terminal_size()
        channel.get_pty(os.environ.get("TERM", "xterm"), size.columns, size.lines)
        channel.exec_command(command)
        return relay(channel, sys.stdin.fileno() if stdin_fd is None else stdin_fd, sys.stdout.fileno() if out_fd is None else out_fd)
    finally:
        client.close()


def wait_until_ready(
    host: str,
    user: str,
    key: paramiko.PKey,
    ready_command: str,
    attempts: int,
    interval: float,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Run `ready_command` until it exits 0. A connection that fails while the VM boots, and a command that exits non-zero, both mean not yet."""
    # paramiko logs a traceback for every connection a booting VM drops; the reason is kept and raised at the end instead.
    transport_log = logging.getLogger("paramiko.transport")
    level = transport_log.level
    transport_log.setLevel(logging.CRITICAL)
    try:
        _poll(host, user, key, ready_command, attempts, interval, sleep)
    finally:
        transport_log.setLevel(level)


def _poll(host: str, user: str, key: paramiko.PKey, ready_command: str, attempts: int, interval: float, sleep: Callable[[float], None]) -> None:
    reason = ""
    started = time.monotonic()
    for attempt in range(attempts):
        if attempt:
            sleep(interval)
        try:
            result = run(host, user, key, ready_command)
        except NOT_READY as error:
            reason = f"{type(error).__name__}: {error}"
        else:
            if result.status == 0:
                LOG.info("%s is ready, %ds after the wait began", host, time.monotonic() - started)
                return
            reason = f"`{ready_command}` exited {result.status}"
        LOG.info("waiting for %s, attempt %d/%d: %s", host, attempt + 1, attempts, reason)
    raise VmError(f"{host} was not ready after {attempts} attempts: {reason}")
