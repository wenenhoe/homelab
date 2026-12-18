from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
import requests
from land_from_vm import device_flow, on_host
from land_from_vm.device_flow import DeviceFlowError, Grant

GRANT = Grant("dev-code", "ABCD-1234", "https://github.com/login/device", interval=5, expires_in=900)


@pytest.fixture
def flow(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The two steps of the device flow, replaced by doubles bound to the real functions: `grant` and `token`."""
    steps = SimpleNamespace(
        grant=create_autospec(device_flow.request_grant, return_value=GRANT),
        token=create_autospec(device_flow.wait_for_token, return_value="ghu_secret"),
    )
    monkeypatch.setattr(device_flow, "request_grant", steps.grant)
    monkeypatch.setattr(device_flow, "wait_for_token", steps.token)
    return steps


def test_gh_reads_the_token_and_git_asks_gh_for_it_without_a_file() -> None:
    environment = on_host.landing_environment("ghu_secret")

    assert environment["GH_TOKEN"] == "ghu_secret"
    assert (environment["GIT_CONFIG_COUNT"], environment["GIT_CONFIG_KEY_0"], environment["GIT_CONFIG_VALUE_0"]) == (
        "1",
        "credential.https://github.com.helper",
        "!gh auth git-credential",
    )
    assert environment["GIT_TERMINAL_PROMPT"] == "0"


def test_the_code_is_shown_and_land_series_runs_with_the_token_in_its_environment_only(
    flow: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    run = create_autospec(subprocess.run, return_value=subprocess.CompletedProcess([], 4))
    monkeypatch.setattr(on_host.subprocess, "run", run)
    monkeypatch.setattr(on_host.requests, "Session", create_autospec(requests.Session))

    status = on_host.main(["--client-id", "Iv1.abc", "--dir", str(tmp_path)])

    assert status == 4
    assert run.call_args.args[0] == [sys.executable, "-m", "land_series", "--ci-only", "--dir", str(tmp_path), "--land"]
    assert run.call_args.kwargs["env"]["GH_TOKEN"] == "ghu_secret"
    output = capsys.readouterr()
    assert "Open https://github.com/login/device and enter ABCD-1234" in output.out
    assert "ghu_secret" not in output.out + output.err
    assert "ghu_secret" not in " ".join(run.call_args.args[0])


def test_a_flow_that_fails_is_reported_and_nothing_is_landed(
    flow: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    flow.token.side_effect = DeviceFlowError("the code expired before it was approved")
    run = create_autospec(subprocess.run)
    monkeypatch.setattr(on_host.subprocess, "run", run)
    monkeypatch.setattr(on_host.requests, "Session", create_autospec(requests.Session))

    assert on_host.main(["--client-id", "Iv1.abc", "--dir", str(tmp_path)]) == 1

    assert "land_from_vm: the code expired before it was approved" in capsys.readouterr().err
    run.assert_not_called()
