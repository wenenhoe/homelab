from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from google.auth.transport.requests import Request
from vm_lifecycle import gcloud_login
from vm_lifecycle.provider import VmError


class Gcloud:
    """Stands in for `subprocess.run`, answering the two `gcloud` calls and recording the configuration directory each saw."""

    def __init__(self, login_status: int = 0, token: str | None = None, token_status: int = 0) -> None:
        self.login_status, self.token, self.token_status = login_status, "ya29.user-token" if token is None else token, token_status
        self.config_dirs: list[Path] = []

    def __call__(self, argv: list[str], env: dict[str, str], **_: object) -> subprocess.CompletedProcess[str]:
        config_dir = Path(env["CLOUDSDK_CONFIG"])
        self.config_dirs.append(config_dir)
        assert config_dir.is_dir()
        if argv[2] == "login":
            return subprocess.CompletedProcess(argv, self.login_status, "", "")
        return subprocess.CompletedProcess(argv, self.token_status, f"{self.token}\n", "")


def test_the_token_is_read_into_memory_and_the_configuration_directory_is_deleted_after(monkeypatch: pytest.MonkeyPatch) -> None:
    gcloud = Gcloud()
    monkeypatch.setattr(gcloud_login.subprocess, "run", gcloud)

    with gcloud_login.logged_in_user() as user:
        assert user.token == "ya29.user-token"
        assert gcloud.config_dirs[0].is_dir()

    assert len(set(gcloud.config_dirs)) == 1
    assert not gcloud.config_dirs[0].exists()


@pytest.mark.parametrize(
    ("gcloud", "message"),
    [
        pytest.param(Gcloud(login_status=1), "did not finish", id="login-fails"),
        pytest.param(Gcloud(token_status=1), "gave no token", id="token-command-fails"),
        pytest.param(Gcloud(token=""), "gave no token", id="token-empty"),
    ],
)
def test_a_login_that_gives_no_token_raises_and_still_deletes_the_directory(monkeypatch: pytest.MonkeyPatch, gcloud: Gcloud, message: str) -> None:
    monkeypatch.setattr(gcloud_login.subprocess, "run", gcloud)

    with pytest.raises(VmError, match=message), gcloud_login.logged_in_user():
        pytest.fail("the block must not run")

    assert not gcloud.config_dirs[0].exists()


def test_the_directory_is_deleted_when_the_work_inside_the_block_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    gcloud = Gcloud()
    monkeypatch.setattr(gcloud_login.subprocess, "run", gcloud)

    with pytest.raises(RuntimeError, match="create failed"), gcloud_login.logged_in_user():
        raise RuntimeError("create failed")

    assert not gcloud.config_dirs[0].exists()


def test_impersonation_names_the_service_account_scope_and_lifetime_and_refreshes(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = create_autospec(gcloud_login.impersonated_credentials.Credentials)
    monkeypatch.setattr(gcloud_login.impersonated_credentials, "Credentials", factory)
    user = create_autospec(gcloud_login.UserCredentials, instance=True)

    result = gcloud_login.impersonate(user, "compute@project.iam.gserviceaccount.com", lifetime=600)

    assert result is factory.return_value
    factory.assert_called_once_with(
        source_credentials=user,
        target_principal="compute@project.iam.gserviceaccount.com",
        target_scopes=["https://www.googleapis.com/auth/cloud-platform"],
        lifetime=600,
    )
    (request,) = factory.return_value.refresh.call_args.args
    assert isinstance(request, Request)
