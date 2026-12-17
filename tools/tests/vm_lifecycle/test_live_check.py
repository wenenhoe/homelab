from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import create_autospec

import paramiko
import pytest
from google.auth.credentials import Credentials
from vm_lifecycle import __main__ as check
from vm_lifecycle.google_cloud import GoogleVmProvider
from vm_lifecycle.provider import CommandResult, Vm, VmError

KEY = paramiko.RSAKey.generate(1024)
VM = Vm("vm-check-1", "203.0.113.5", "operator", KEY, "us-west1-a", "true")
ARGS = ["--project", "proj", "--service-account", "compute@proj.iam.gserviceaccount.com"]


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> GoogleVmProvider:
    fake = create_autospec(GoogleVmProvider, instance=True)
    fake.create.return_value = VM
    fake.run.return_value = CommandResult(0, "Linux", "")

    @contextmanager
    def login() -> Iterator[Credentials]:
        yield create_autospec(Credentials, instance=True)

    monkeypatch.setattr(check, "logged_in_user", login)
    monkeypatch.setattr(check, "impersonate", create_autospec(check.impersonate))
    monkeypatch.setattr(check, "GoogleVmProvider", create_autospec(GoogleVmProvider, return_value=fake))
    monkeypatch.setattr(check.ssh, "generate_key", lambda: KEY)
    return fake


def test_a_vm_is_built_the_command_run_on_it_and_the_vm_destroyed(provider: GoogleVmProvider, capsys: pytest.CaptureFixture[str]) -> None:
    assert check.main([*ARGS, "--command", "uname -a"]) == 0

    provider.run.assert_called_once_with(VM, "uname -a")
    provider.destroy.assert_called_once_with(VM)
    assert "`uname -a` exited 0\nLinux" in capsys.readouterr().out


def test_the_exit_status_of_the_command_is_the_exit_status(provider: GoogleVmProvider) -> None:
    provider.run.return_value = CommandResult(7, "", "boom")

    assert check.main(ARGS) == 7
    provider.destroy.assert_called_once_with(VM)


def test_a_failure_to_build_is_reported_and_exits_one(provider: GoogleVmProvider, capsys: pytest.CaptureFixture[str]) -> None:
    provider.create.side_effect = VmError("no zone could create the VM")

    assert check.main(ARGS) == 1
    assert "vm_lifecycle: no zone could create the VM" in capsys.readouterr().err
    provider.destroy.assert_not_called()


def test_the_check_prints_the_progress_the_package_logs(provider: GoogleVmProvider, monkeypatch: pytest.MonkeyPatch) -> None:
    import logging

    package_log = logging.getLogger("vm_lifecycle")
    monkeypatch.setattr(package_log, "handlers", [])
    monkeypatch.setattr(package_log, "level", logging.NOTSET)

    check.main(ARGS)

    assert [type(handler) for handler in package_log.handlers] == [logging.StreamHandler]
    assert package_log.level == logging.INFO
