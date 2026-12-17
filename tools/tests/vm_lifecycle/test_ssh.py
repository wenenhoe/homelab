from __future__ import annotations

from unittest.mock import call, create_autospec

import paramiko
import pytest
from _ssh_objects import exec_result
from vm_lifecycle import ssh
from vm_lifecycle.provider import CommandResult, VmError


@pytest.fixture(scope="module")
def key() -> paramiko.RSAKey:
    return paramiko.RSAKey.generate(1024)


def test_public_line_carries_the_key_type_the_encoded_key_and_the_comment(key: paramiko.RSAKey) -> None:
    assert ssh.public_line(key, "run-1") == f"ssh-rsa {key.get_base64()} run-1"


def test_private_text_is_a_pem_key_that_loads_back_as_the_same_key(key: paramiko.RSAKey) -> None:
    import io

    assert paramiko.RSAKey.from_private_key(io.StringIO(ssh.private_text(key))) == key


def test_run_connects_with_the_key_and_no_agent_and_returns_status_and_output(
    monkeypatch: pytest.MonkeyPatch, ssh_client: paramiko.SSHClient, key: paramiko.RSAKey
) -> None:
    ssh_client.exec_command.return_value = exec_result(stdout=b"hello\n", stderr=b"warn\n", exit_status=3)
    monkeypatch.setattr(ssh.paramiko, "SSHClient", lambda: ssh_client)

    result = ssh.run("203.0.113.5", "operator", key, "echo hello")

    assert result == CommandResult(3, "hello", "warn")
    ssh_client.connect.assert_called_once_with(
        "203.0.113.5", username="operator", pkey=key, timeout=15, banner_timeout=15, auth_timeout=15, allow_agent=False, look_for_keys=False
    )
    ssh_client.exec_command.assert_called_once_with("echo hello", timeout=600)
    ssh_client.close.assert_called_once_with()


def test_run_closes_the_connection_when_the_command_cannot_start(monkeypatch: pytest.MonkeyPatch, ssh_client: paramiko.SSHClient, key: paramiko.RSAKey) -> None:
    ssh_client.exec_command.side_effect = paramiko.SSHException("channel closed")
    monkeypatch.setattr(ssh.paramiko, "SSHClient", lambda: ssh_client)

    with pytest.raises(paramiko.SSHException, match="channel closed"):
        ssh.run("203.0.113.5", "operator", key, "true")

    ssh_client.close.assert_called_once_with()


def test_wait_treats_every_error_a_booting_vm_raises_as_not_ready_yet(monkeypatch: pytest.MonkeyPatch, key: paramiko.RSAKey) -> None:
    attempts = create_autospec(
        ssh.run,
        side_effect=[
            TimeoutError("timed out"),
            ConnectionRefusedError("refused"),
            paramiko.AuthenticationException("rejected"),
            CommandResult(1, "", ""),
            CommandResult(0, "", ""),
        ],
    )
    monkeypatch.setattr(ssh, "run", attempts)
    sleeps: list[float] = []

    ssh.wait_until_ready("203.0.113.5", "operator", key, "test -f /ready", attempts=5, interval=10, sleep=sleeps.append)

    assert attempts.call_args_list == [call("203.0.113.5", "operator", key, "test -f /ready")] * 5
    assert sleeps == [10, 10, 10, 10]


def test_wait_gives_up_after_the_attempts_and_names_the_last_reason(monkeypatch: pytest.MonkeyPatch, key: paramiko.RSAKey) -> None:
    monkeypatch.setattr(ssh, "run", create_autospec(ssh.run, return_value=CommandResult(1, "", "")))

    with pytest.raises(VmError, match=r"203\.0\.113\.5 was not ready after 3 attempts: `test -f /ready` exited 1"):
        ssh.wait_until_ready("203.0.113.5", "operator", key, "test -f /ready", attempts=3, interval=0, sleep=lambda _seconds: None)


def test_wait_does_not_hide_an_error_that_is_not_a_boot_symptom(monkeypatch: pytest.MonkeyPatch, key: paramiko.RSAKey) -> None:
    monkeypatch.setattr(ssh, "run", create_autospec(ssh.run, side_effect=ValueError("bad argument")))

    with pytest.raises(ValueError, match="bad argument"):
        ssh.wait_until_ready("203.0.113.5", "operator", key, "true", attempts=3, interval=0, sleep=lambda _seconds: None)


def test_paramiko_transport_logging_is_silenced_while_waiting_and_restored_after(monkeypatch: pytest.MonkeyPatch, key: paramiko.RSAKey) -> None:
    import logging

    transport_log = logging.getLogger("paramiko.transport")
    monkeypatch.setattr(transport_log, "level", logging.WARNING)
    levels: list[int] = []

    def fake_run(*_args: object) -> CommandResult:
        levels.append(transport_log.level)
        return CommandResult(0, "", "")

    monkeypatch.setattr(ssh, "run", fake_run)

    ssh.wait_until_ready("203.0.113.5", "operator", key, "true", attempts=1, interval=0)

    assert levels == [logging.CRITICAL]
    assert transport_log.level == logging.WARNING


def test_paramiko_transport_logging_is_restored_when_the_wait_gives_up(monkeypatch: pytest.MonkeyPatch, key: paramiko.RSAKey) -> None:
    import logging

    transport_log = logging.getLogger("paramiko.transport")
    monkeypatch.setattr(transport_log, "level", logging.WARNING)
    monkeypatch.setattr(ssh, "run", create_autospec(ssh.run, side_effect=TimeoutError("timed out")))

    with pytest.raises(VmError, match="not ready after 1 attempts"):
        ssh.wait_until_ready("203.0.113.5", "operator", key, "true", attempts=1, interval=0)

    assert transport_log.level == logging.WARNING


def test_each_attempt_that_fails_is_reported_with_its_reason_and_the_ready_one_is_too(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, key: paramiko.RSAKey
) -> None:
    import logging

    monkeypatch.setattr(ssh, "run", create_autospec(ssh.run, side_effect=[TimeoutError("timed out"), CommandResult(1, "", ""), CommandResult(0, "", "")]))

    with caplog.at_level(logging.INFO, logger="vm_lifecycle"):
        ssh.wait_until_ready("203.0.113.5", "operator", key, "test -f /ready", attempts=5, interval=0, sleep=lambda _seconds: None)

    assert [record.getMessage() for record in caplog.records][:2] == [
        "waiting for 203.0.113.5, attempt 1/5: TimeoutError: timed out",
        "waiting for 203.0.113.5, attempt 2/5: `test -f /ready` exited 1",
    ]
    assert caplog.records[2].getMessage().startswith("203.0.113.5 is ready")


def test_run_writes_the_input_to_the_command_and_closes_it(monkeypatch: pytest.MonkeyPatch, ssh_client: paramiko.SSHClient, key: paramiko.RSAKey) -> None:
    streams = exec_result(stdout=b"stored\n")
    stdin_stream = streams[0]
    stdin_stream.channel.shutdown_write = create_autospec(stdin_stream.channel.shutdown_write)
    ssh_client.exec_command.return_value = streams
    monkeypatch.setattr(ssh.paramiko, "SSHClient", lambda: ssh_client)

    result = ssh.run("203.0.113.5", "operator", key, "cat > file", stdin=b"series bytes")

    assert result == CommandResult(0, "stored", "")
    stdin_stream.write.assert_called_once_with(b"series bytes")
    stdin_stream.channel.shutdown_write.assert_called_once_with()


def _pipe() -> tuple[int, int]:
    import os

    return os.pipe()


def test_relay_copies_keystrokes_to_the_channel_and_output_to_the_screen_and_returns_the_exit_status() -> None:
    import os

    channel = create_autospec(paramiko.Channel, instance=True)
    channel.recv.side_effect = [b"Approve? ", b""]
    channel.recv_exit_status.return_value = 3
    keys_read, keys_written = _pipe()
    screen_read, screen_written = _pipe()
    os.write(keys_written, b"y\n")
    steps = iter([(False, True), (True, False), (True, False)])

    status = ssh.relay(channel, keys_read, screen_written, wait=lambda _channel, _fd: next(steps))

    assert status == 3
    channel.send.assert_called_once_with(b"y\n")
    assert os.read(screen_read, 100) == b"Approve? "


def test_relay_closes_the_channels_input_when_the_local_input_ends() -> None:
    import os

    channel = create_autospec(paramiko.Channel, instance=True)
    channel.recv.return_value = b""
    keys_read, keys_written = _pipe()
    _, screen_written = _pipe()
    os.close(keys_written)
    watched: list[int | None] = []

    def wait(_channel: paramiko.Channel, fd: int | None) -> tuple[bool, bool]:
        watched.append(fd)
        return (False, True) if fd is not None else (True, False)

    ssh.relay(channel, keys_read, screen_written, wait=wait)

    channel.shutdown_write.assert_called_once_with()
    assert watched == [keys_read, None]


def test_relay_puts_a_terminal_in_raw_mode_and_restores_it() -> None:
    import os
    import pty
    import termios

    master, slave = pty.openpty()
    before = termios.tcgetattr(slave)
    channel = create_autospec(paramiko.Channel, instance=True)
    channel.recv.return_value = b""
    modes: list[list] = []

    def wait(_channel: paramiko.Channel, _fd: int | None) -> tuple[bool, bool]:
        modes.append(termios.tcgetattr(slave))
        return True, False

    ssh.relay(channel, slave, os.open(os.devnull, os.O_WRONLY), wait=wait)

    assert not modes[0][3] & termios.ICANON
    assert termios.tcgetattr(slave) == before
    os.close(master)


def test_waiting_names_the_channel_and_the_input_that_have_something_to_read(monkeypatch: pytest.MonkeyPatch) -> None:
    import select

    channel = create_autospec(paramiko.Channel, instance=True)
    monkeypatch.setattr(ssh.select, "select", create_autospec(select.select, return_value=([channel], [], [])))

    assert ssh._wait_for_input(channel, 7) == (True, False)
    ssh.select.select.assert_called_once_with([channel, 7], [], [])
    assert ssh._wait_for_input(channel, None) == (True, False)


def test_interactive_opens_a_terminal_on_the_vm_runs_the_command_and_returns_its_status(
    monkeypatch: pytest.MonkeyPatch, ssh_client: paramiko.SSHClient, key: paramiko.RSAKey
) -> None:
    channel = create_autospec(paramiko.Channel, instance=True)
    transport = create_autospec(paramiko.Transport, instance=True)
    transport.open_session.return_value = channel
    monkeypatch.setattr(ssh_client, "get_transport", create_autospec(ssh_client.get_transport, return_value=transport))
    monkeypatch.setattr(ssh.paramiko, "SSHClient", lambda: ssh_client)
    monkeypatch.setattr(ssh, "relay", create_autospec(ssh.relay, return_value=5))
    monkeypatch.setenv("TERM", "xterm-256color")

    status = ssh.interactive("203.0.113.5", "operator", key, "land it", stdin_fd=10, out_fd=11)

    assert status == 5
    ssh.relay.assert_called_once_with(channel, 10, 11)
    assert channel.get_pty.call_args.args[0] == "xterm-256color"
    channel.exec_command.assert_called_once_with("land it")
    ssh_client.close.assert_called_once_with()


def test_interactive_says_so_when_the_connection_closed_before_the_command(
    monkeypatch: pytest.MonkeyPatch, ssh_client: paramiko.SSHClient, key: paramiko.RSAKey
) -> None:
    monkeypatch.setattr(ssh_client, "get_transport", create_autospec(ssh_client.get_transport, return_value=None))
    monkeypatch.setattr(ssh.paramiko, "SSHClient", lambda: ssh_client)

    with pytest.raises(VmError, match="closed before the command could start"):
        ssh.interactive("203.0.113.5", "operator", key, "land it")

    ssh_client.close.assert_called_once_with()
