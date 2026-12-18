from __future__ import annotations

import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import create_autospec

import paramiko
import pytest
from google.auth.credentials import Credentials
from land_from_vm import __main__ as command
from land_from_vm import steps
from vm_lifecycle.google_cloud import GoogleVmProvider
from vm_lifecycle.provider import CommandResult, Vm, VmError

KEY = paramiko.RSAKey.generate(1024)
VM = Vm("land-from-vm-1", "203.0.113.5", "lander", KEY, "us-west1-a", steps.READY_COMMAND)


@pytest.fixture
def series(tmp_path: Path) -> Path:
    path = tmp_path / "0001-layer.series"
    path.write_bytes(b"0001a layer\n")
    return path


def arguments(series: Path) -> list[str]:
    return [str(series), "--project", "proj", "--service-account", "compute@proj.iam.gserviceaccount.com", "--client-id", "Iv1.abc"]


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> GoogleVmProvider:
    fake = create_autospec(GoogleVmProvider, instance=True)
    fake.create.return_value = VM
    fake.run.return_value = CommandResult(0, "", "")

    @contextmanager
    def login() -> Iterator[Credentials]:
        yield create_autospec(Credentials, instance=True)

    monkeypatch.setattr(command, "logged_in_user", login)
    monkeypatch.setattr(command, "impersonate", create_autospec(command.impersonate))
    monkeypatch.setattr(command, "GoogleVmProvider", create_autospec(GoogleVmProvider, return_value=fake))
    monkeypatch.setattr(command, "git_identity", lambda: ("Ada Lovelace", "ada@example.org"))
    monkeypatch.setattr(command, "show_progress", lambda *_names: None)
    monkeypatch.setattr(command.ssh, "generate_key", lambda: KEY)
    monkeypatch.setattr(command.ssh, "interactive", create_autospec(command.ssh.interactive, return_value=0))
    return fake


def test_the_vm_is_set_up_the_series_uploaded_and_landed_on_its_terminal_and_the_vm_destroyed(provider: GoogleVmProvider, series: Path) -> None:
    assert command.main(arguments(series)) == 0

    timing, setup, upload = provider.run.call_args_list
    assert timing.args == (VM, steps.TIMING_COMMAND)
    assert setup.args == (VM, steps.checkout_command(command.REPO_URL))
    assert setup.kwargs == {"stdin": steps.CHECKOUT_SCRIPT.encode()}
    assert upload.args == (VM, steps.upload_command("0001-layer.series"))
    assert upload.kwargs == {"stdin": b"0001a layer\n"}
    command.ssh.interactive.assert_called_once_with("203.0.113.5", "lander", KEY, steps.land_command("Iv1.abc", "Ada Lovelace", "ada@example.org"))
    provider.destroy.assert_called_once_with(VM)


def test_the_vm_is_built_for_landing_with_the_startup_script_and_a_machine_that_holds_the_replay(provider: GoogleVmProvider, series: Path) -> None:
    command.main(arguments(series))

    request = provider.create.call_args.args[0]
    assert (request.user, request.startup_script, request.ready_command) == ("lander", steps.STARTUP_SCRIPT, steps.READY_COMMAND)
    assert command.GoogleVmProvider.call_args.args[2:] == (list(command.DEFAULT_ZONES), list(steps.MACHINE_TYPES))
    assert command.GoogleVmProvider.call_args.kwargs == {"disk_gb": steps.DISK_GB}


def test_what_the_landing_exits_with_is_what_the_command_exits_with(provider: GoogleVmProvider, series: Path) -> None:
    command.ssh.interactive.return_value = 2

    assert command.main(arguments(series)) == 2
    provider.destroy.assert_called_once_with(VM)


def test_a_checkout_that_fails_stops_before_the_upload_and_still_destroys_the_vm(
    provider: GoogleVmProvider, series: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    provider.run.side_effect = [CommandResult(0, "", ""), CommandResult(1, "", "uv sync failed")]

    assert command.main(arguments(series)) == 1

    assert "the checkout failed on the VM (1): uv sync failed" in capsys.readouterr().err
    assert provider.run.call_count == 2
    command.ssh.interactive.assert_not_called()
    provider.destroy.assert_called_once_with(VM)


def test_an_upload_that_fails_stops_before_landing(provider: GoogleVmProvider, series: Path, capsys: pytest.CaptureFixture[str]) -> None:
    provider.run.side_effect = [CommandResult(0, "", ""), CommandResult(0, "", ""), CommandResult(1, "", "disk full")]

    assert command.main(arguments(series)) == 1

    assert "0001-layer.series was not stored on the VM: disk full" in capsys.readouterr().err
    command.ssh.interactive.assert_not_called()
    provider.destroy.assert_called_once_with(VM)


def test_a_file_that_is_not_a_series_is_refused_before_anything_is_built(
    provider: GoogleVmProvider, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "notes.txt"
    other.write_text("x")

    assert command.main(arguments(other)) == 1

    assert "notes.txt is not a `.series` file" in capsys.readouterr().err
    provider.create.assert_not_called()


def test_a_series_file_that_cannot_be_read_is_named(provider: GoogleVmProvider, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert command.main(arguments(tmp_path / "missing.series")) == 1

    assert "missing.series cannot be read" in capsys.readouterr().err
    provider.create.assert_not_called()


def test_two_files_with_one_name_are_refused(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first, second = tmp_path / "a" / "x.series", tmp_path / "b" / "x.series"
    first.write_bytes(b"1")
    second.write_bytes(b"2")

    with pytest.raises(VmError, match=r"two files are named x\.series"):
        command.read_series([first, second])


@pytest.mark.parametrize(
    ("config", "missing"),
    [
        pytest.param({"user.name": "", "user.email": "a@b"}, "user.name", id="no-name"),
        pytest.param({"user.name": "Ada", "user.email": ""}, "user.email", id="no-email"),
    ],
)
def test_a_machine_with_no_git_identity_says_which_setting_to_make(monkeypatch: pytest.MonkeyPatch, config: dict[str, str], missing: str) -> None:
    def fake_run(argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        value = config[argv[-1]]
        return subprocess.CompletedProcess(argv, 0 if value else 1, f"{value}\n" if value else "", "")

    monkeypatch.setattr(command.subprocess, "run", fake_run)

    with pytest.raises(VmError, match=f"git has no `{missing}` here"):
        command.git_identity()


def test_the_git_identity_is_the_configured_name_and_email(monkeypatch: pytest.MonkeyPatch) -> None:
    config = {"user.name": "Ada Lovelace", "user.email": "ada@example.org"}
    monkeypatch.setattr(command.subprocess, "run", lambda argv, **_: subprocess.CompletedProcess(argv, 0, f"{config[argv[-1]]}\n", ""))

    assert command.git_identity() == ("Ada Lovelace", "ada@example.org")


def test_a_long_failure_shows_the_end_of_what_the_vm_printed(provider: GoogleVmProvider, series: Path, capsys: pytest.CaptureFixture[str]) -> None:
    provider.run.return_value = CommandResult(1, "", "x" * 600 + "the cause is here")

    assert command.main(arguments(series)) == 1

    message = capsys.readouterr().err
    assert message.strip().endswith("x" * 600 + "the cause is here")


def test_series_files_that_landed_are_deleted_after_the_vm_is_destroyed(provider: GoogleVmProvider, series: Path) -> None:
    provider.destroy.side_effect = lambda _vm: pytest.fail("destroyed") if not series.exists() else None

    assert command.main(arguments(series)) == 0

    assert not series.exists()


def test_series_files_are_kept_with_keep(provider: GoogleVmProvider, series: Path) -> None:
    assert command.main([*arguments(series), "--keep"]) == 0

    assert series.read_bytes() == b"0001a layer\n"


def test_series_files_are_kept_when_the_landing_did_not_succeed(provider: GoogleVmProvider, series: Path) -> None:
    command.ssh.interactive.return_value = 1

    assert command.main(arguments(series)) == 1

    assert series.exists()


def test_a_series_file_that_cannot_be_deleted_is_named_and_the_run_still_succeeds(
    provider: GoogleVmProvider, series: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(Path, "unlink", create_autospec(Path.unlink, side_effect=PermissionError(13, "Permission denied")))

    assert command.main(arguments(series)) == 0

    assert "0001-layer.series landed but was not deleted: Permission denied" in capsys.readouterr().err


def test_the_first_boot_timing_is_shown_and_a_machine_without_it_does_not_stop_the_run(
    provider: GoogleVmProvider, series: Path, caplog: pytest.LogCaptureFixture
) -> None:
    provider.run.side_effect = [CommandResult(0, "started 40.0\nswap 41.5\napt-install 300.0\n", ""), CommandResult(0, "", ""), CommandResult(0, "", "")]

    with caplog.at_level("INFO", logger="land_from_vm"):
        assert command.main([*arguments(series), "--keep"]) == 0

    assert "first boot, apt-install: 300s since boot (+258s)" in caplog.text

    provider.run.side_effect = [CommandResult(1, "", "no file"), CommandResult(0, "", ""), CommandResult(0, "", "")]
    assert command.main(arguments(series)) == 0
