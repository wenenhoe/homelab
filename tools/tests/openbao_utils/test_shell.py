"""Unit tests for openbao_utils.shell.

Run via `uv run pytest tools/tests/ -v`. Every subprocess/SSH/Vault
call is mocked; nothing here spawns a real shell, touches a real
`security` host, or a real OpenBao. fetch_root_cert/vault_login come
from utils.repo/openbao_utils.client - tested once, directly, in their
own test files. This file only tests shell.py's own remaining
logic: the version check, session spawning, main()'s wiring, and
SIGHUP-triggered cleanup (ADR 0106).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import create_autospec, patch

import pytest
from _responses import response
from openbao_utils import shell


class TestLocalBaoVersion:
    @patch("openbao_utils.shell.subprocess.run", autospec=True)
    def test_extracts_the_dotted_version(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess([], returncode=0, stdout=b"OpenBao v2.6.2 (dd9c19c37a878cf4a81b18efb8d6f0599c7da923)")
        assert shell.local_bao_version() == "2.6.2"

    @patch("openbao_utils.shell.subprocess.run", autospec=True)
    def test_asks_the_bao_binary_for_its_version_with_a_timeout_and_without_raising_on_failure(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess([], returncode=0, stdout=b"OpenBao v2.6.2")

        shell.local_bao_version()

        mock_run.assert_called_once_with(["bao", "version"], capture_output=True, timeout=shell.TIMEOUT_SECONDS, check=False)

    @patch("openbao_utils.shell.subprocess.run", side_effect=subprocess.TimeoutExpired(["bao"], 1), autospec=True)
    def test_returns_none_when_bao_hangs(self, mock_run):
        assert shell.local_bao_version() is None

    @patch("openbao_utils.shell.subprocess.run", autospec=True)
    def test_returns_none_on_unparseable_output(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess([], returncode=0, stdout=b"not a version string")
        assert shell.local_bao_version() is None

    @patch("openbao_utils.shell.subprocess.run", autospec=True)
    def test_returns_none_on_nonzero_exit(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess([], returncode=127, stdout=b"")
        assert shell.local_bao_version() is None

    @patch("openbao_utils.shell.subprocess.run", side_effect=FileNotFoundError, autospec=True)
    def test_returns_none_when_bao_isnt_installed(self, mock_run):
        assert shell.local_bao_version() is None


class TestServerVersion:
    def test_returns_the_version_field_from_a_dict_response(self, hvac_client):
        hvac_client.sys.read_health_status.return_value = {"initialized": True, "sealed": False, "version": "2.6.2"}
        assert shell.server_version(hvac_client) == "2.6.2"

    def test_returns_none_for_a_non_dict_response(self, hvac_client):
        # hvac's JSONAdapter only decodes a 200 into a dict - a sealed
        # (503) or uninitialized (501) server comes back as a raw
        # requests.Response instead, per openbao.org's own /sys/health
        # docs. Treated the same as any other read failure here.
        hvac_client.sys.read_health_status.return_value = response(503)
        assert shell.server_version(hvac_client) is None

    def test_returns_none_on_any_exception(self, hvac_client):
        hvac_client.sys.read_health_status.side_effect = RuntimeError("boom")
        assert shell.server_version(hvac_client) is None


class TestWarnOnVersionMismatch:
    @patch.object(shell, "server_version", return_value="2.6.1", autospec=True)
    @patch.object(shell, "local_bao_version", return_value="2.6.2", autospec=True)
    def test_warns_on_mismatch(self, _mock_local, _mock_remote, hvac_client):
        with patch("sys.stderr", autospec=True) as mock_stderr:
            shell.warn_on_version_mismatch(hvac_client)
        written = "".join(c.args[0] for c in mock_stderr.write.call_args_list if c.args)
        assert "2.6.2" in written
        assert "2.6.1" in written

    @patch.object(shell, "server_version", return_value="2.6.2", autospec=True)
    @patch.object(shell, "local_bao_version", return_value="2.6.2", autospec=True)
    def test_silent_on_match(self, _mock_local, _mock_remote, hvac_client):
        with patch("sys.stderr", autospec=True) as mock_stderr:
            shell.warn_on_version_mismatch(hvac_client)
        mock_stderr.write.assert_not_called()

    @patch.object(shell, "server_version", return_value=None, autospec=True)
    @patch.object(shell, "local_bao_version", return_value="2.6.2", autospec=True)
    def test_silent_when_either_side_is_unknown(self, _mock_local, _mock_remote, hvac_client):
        with patch("sys.stderr", autospec=True) as mock_stderr:
            shell.warn_on_version_mismatch(hvac_client)
        mock_stderr.write.assert_not_called()


class TestSpawnSession:
    @patch("openbao_utils.shell.subprocess.call", return_value=7, autospec=True)
    def test_spawns_the_env_shell_and_returns_its_exit_code(self, mock_call):
        env = {"SHELL": "/bin/zsh", "BAO_TOKEN": "x"}
        assert shell.spawn_session(env) == 7
        mock_call.assert_called_once_with(["/bin/zsh"], env=env)

    @patch("openbao_utils.shell.subprocess.call", autospec=True)
    def test_defaults_to_bin_sh_when_shell_isnt_set(self, mock_call):
        shell.spawn_session({})
        mock_call.assert_called_once_with(["/bin/sh"], env={})

    @patch("openbao_utils.shell.subprocess.call", side_effect=KeyboardInterrupt, autospec=True)
    def test_ctrl_c_returns_130_instead_of_raising(self, mock_call):
        assert shell.spawn_session({"SHELL": "/bin/sh"}) == 130


class TestRevoke:
    """_revoke's own idempotency guard, isolated from main()'s wiring -
    both the finally block and the SIGHUP handler can reach it for the
    same session (ADR 0106)."""

    def test_clears_the_token_after_revoking(self, hvac_client):
        hvac_client.token = "fake-token"
        shell._revoke(hvac_client)
        hvac_client.auth.token.revoke_self.assert_called_once()
        assert hvac_client.token is None

    def test_a_second_call_is_a_silent_no_op(self, hvac_client):
        hvac_client.token = None  # as if _revoke already ran once
        shell._revoke(hvac_client)
        hvac_client.auth.token.revoke_self.assert_not_called()

    def test_a_client_that_never_logged_in_is_a_no_op(self, capsys):
        assert shell._revoke(None) is None
        assert capsys.readouterr().err == ""


@pytest.fixture(autouse=True)
def restore_sighup_handler():
    """main() installs a process-wide SIGHUP handler that closes over its own client; put the original back so it doesn't outlive the test."""
    original = signal.getsignal(signal.SIGHUP)
    yield
    signal.signal(signal.SIGHUP, original)


@pytest.fixture
def logged_in_client(hvac_client):
    hvac_client.token = "fake-token"
    return hvac_client


@pytest.fixture
def mocks(logged_in_client, monkeypatch):
    mocks = {
        "hvac_client_cls": create_autospec(shell.hvac.Client, return_value=logged_in_client),
        "vault_login": create_autospec(shell.vault_login),
        "fetch_root_cert": create_autospec(shell.fetch_root_cert, return_value="fake-root-ca-pem"),
        "warn": create_autospec(shell.warn_on_version_mismatch),
        "spawn": create_autospec(shell.spawn_session, return_value=0),
        "getpass": create_autospec(shell.getpass.getpass, return_value="fake-secret-id"),
        "base_url": create_autospec(shell.openbao_base_url, return_value="https://openbao.example.com:8200"),
        "hostname": create_autospec(shell.openbao_hostname, return_value="openbao.example.com"),
    }
    monkeypatch.setattr(shell.hvac, "Client", mocks["hvac_client_cls"])
    monkeypatch.setattr(shell, "vault_login", mocks["vault_login"])
    monkeypatch.setattr(shell, "fetch_root_cert", mocks["fetch_root_cert"])
    monkeypatch.setattr(shell, "warn_on_version_mismatch", mocks["warn"])
    monkeypatch.setattr(shell, "spawn_session", mocks["spawn"])
    monkeypatch.setattr(shell.getpass, "getpass", mocks["getpass"])
    monkeypatch.setattr(shell, "openbao_base_url", mocks["base_url"])
    monkeypatch.setattr(shell, "openbao_hostname", mocks["hostname"])
    return mocks


def run_main(argv):
    with patch.object(sys, "argv", argv):
        return shell.main()


@pytest.mark.usefixtures("mocks")
class TestMain:
    """hvac.Client, vault_login, and the root-cert fetch are all
    mocked - this only tests main()'s own wiring: argv parsing, env
    construction, and that cleanup (revoke + temp-file removal) always
    runs."""

    def test_logs_in_with_the_given_role_id_and_prompted_secret_id(self, mocks, logged_in_client):
        run_main(["shell.py", "some-role-id"])
        mocks["vault_login"].assert_called_once_with(logged_in_client, "some-role-id", "fake-secret-id")

    def test_fetches_the_root_cert_fresh_over_ssh(self, mocks):
        trusted = []

        def spy(env):
            # Read from inside the spawn call, before main()'s own
            # finally-block cleanup deletes the file.
            trusted.append(Path(env["BAO_CACERT"]).read_text())
            return 0

        mocks["spawn"].side_effect = spy
        run_main(["shell.py", "some-role-id"])

        mocks["fetch_root_cert"].assert_called_once()
        assert trusted == ["fake-root-ca-pem"]

    def test_spawns_with_bao_env_vars_set_from_the_login(self, mocks):
        captured_env = {}

        def spy(env):
            captured_env.update(env)
            # Checked from inside the spawn call, before main()'s own
            # finally-block cleanup deletes it.
            captured_env["_ca_existed_during_session"] = Path(env["BAO_CACERT"]).exists()
            return 0

        mocks["spawn"].side_effect = spy
        run_main(["shell.py", "some-role-id"])
        assert captured_env["BAO_ADDR"] == "https://openbao.example.com:8200"
        assert captured_env["BAO_TLS_SERVER_NAME"] == "openbao.example.com"
        assert captured_env["BAO_TOKEN"] == "fake-token"
        assert captured_env["_ca_existed_during_session"]

    def test_builds_the_client_for_the_server_url_trusting_the_fetched_root_with_a_timeout(self, mocks):
        trusted = []

        def spy(env):
            trusted.append((Path(env["BAO_CACERT"]).name, Path(env["BAO_CACERT"]).read_text()))
            return 0

        mocks["spawn"].side_effect = spy
        run_main(["shell.py", "some-role-id"])

        kwargs = mocks["hvac_client_cls"].call_args.kwargs
        assert kwargs["url"] == "https://openbao.example.com:8200"
        assert kwargs["timeout"] == shell.TIMEOUT_SECONDS
        (name, cert) = trusted[0]
        assert kwargs["verify"].endswith(name)
        assert name.endswith("-openbao-root-ca")
        assert cert == "fake-root-ca-pem"

    def test_checks_the_version_against_the_server_once_logged_in(self, mocks, logged_in_client):
        run_main(["shell.py", "some-role-id"])

        mocks["warn"].assert_called_once_with(logged_in_client)

    def test_returns_the_spawned_shells_exit_code(self, mocks):
        mocks["spawn"].return_value = 7
        assert run_main(["shell.py", "some-role-id"]) == 7

    def test_revokes_the_token_after_the_session_ends(self, mocks, logged_in_client):
        revoked_during_session = []

        def spy(env):
            revoked_during_session.append(logged_in_client.auth.token.revoke_self.called)
            return 0

        mocks["spawn"].side_effect = spy
        run_main(["shell.py", "some-role-id"])

        assert revoked_during_session == [False]
        logged_in_client.auth.token.revoke_self.assert_called_once()

    def test_deletes_the_temp_ca_file_after_the_session_ends(self, mocks):
        captured_paths = []

        def spy(env):
            captured_paths.append(env["BAO_CACERT"])
            return 0

        mocks["spawn"].side_effect = spy
        run_main(["shell.py", "some-role-id"])
        assert not Path(captured_paths[0]).exists()

    def test_does_not_revoke_when_login_itself_fails(self, mocks, hvac_client):
        # A real hvac.Client's own .token stays None until a login call
        # actually sets it - mimicked here since vault_login is mocked
        # out and would otherwise leave setUp's placeholder token in
        # place despite the "failed" login.
        hvac_client.token = None
        mocks["vault_login"].side_effect = RuntimeError("bad credentials")
        with pytest.raises(RuntimeError):
            run_main(["shell.py", "some-role-id"])
        hvac_client.auth.token.revoke_self.assert_not_called()

    def test_still_deletes_the_temp_ca_file_when_login_itself_fails(self, mocks, hvac_client):
        hvac_client.token = None
        mocks["vault_login"].side_effect = RuntimeError("bad credentials")
        with patch("openbao_utils.shell.Path", autospec=True) as mock_path_cls, pytest.raises(RuntimeError):
            run_main(["shell.py", "some-role-id"])
        mock_path_cls.return_value.unlink.assert_called_once_with(missing_ok=True)

    def test_revoke_failure_doesnt_prevent_the_session_from_completing(self, hvac_client):
        hvac_client.auth.token.revoke_self.side_effect = RuntimeError("network blip")
        with patch("sys.stderr", autospec=True):
            result = run_main(["shell.py", "some-role-id"])
        assert result == 0

    def test_sighup_mid_session_still_revokes_and_removes_the_ca_file(self, mocks, hvac_client):
        # Actually raises real SIGHUP against this test process while
        # spawn_session is "running", rather than calling the internal
        # handler directly - the whole point (ADR 0106) is that
        # Python's own signal delivery interrupts a blocking call and
        # still runs cleanup, which a direct call wouldn't exercise.
        captured = {}

        def spy(env):
            captured["ca_path"] = env["BAO_CACERT"]
            os.kill(os.getpid(), signal.SIGHUP)
            return 0  # unreachable if the handler does its job

        mocks["spawn"].side_effect = spy
        with pytest.raises(SystemExit) as excinfo:
            run_main(["shell.py", "some-role-id"])
        assert excinfo.value.code == 1
        hvac_client.auth.token.revoke_self.assert_called_once()
        assert not Path(captured["ca_path"]).exists()
