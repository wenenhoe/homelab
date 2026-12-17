"""The ssh hop to a VM built for one run, over paramiko.

The host key is trusted on first use (`AutoAddPolicy`), the same rule as the other ssh calls in the repo
(docs/decisions/0104-which-client-library-each-external-service-uses/revision-001.md); the VM is new, so no key is known.
"""

from __future__ import annotations

import io
import logging
import socket
import time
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


def run(host: str, user: str, key: paramiko.PKey, command: str, connect_timeout: float = 15, command_timeout: float = 600) -> CommandResult:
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
    try:
        _, stdout, stderr = client.exec_command(command, timeout=command_timeout)
        status = stdout.channel.recv_exit_status()
        return CommandResult(status, stdout.read().decode().strip(), stderr.read().decode().strip())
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
