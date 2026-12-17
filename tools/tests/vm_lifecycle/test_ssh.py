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
