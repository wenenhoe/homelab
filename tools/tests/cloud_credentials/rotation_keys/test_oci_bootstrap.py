"""Unit tests for cloud_credentials.rotation_keys.oci_bootstrap.

Run via `uv run pytest tools/tests/ -v`. Every HTTP call is mocked;
nothing here talks to a real tenancy or registers/regenerates a real
Confidential Application.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, call, create_autospec, patch

import hvac
import pytest
import requests
from _oci_objects import apps_response
from _responses import response
from _sessions import stubbed_session
from cloud_credentials.rotation_keys import oci_bootstrap


def seed_scim_app_credentials(rotation_vault):
    rotation_vault.seed("_rotation-key-oci-domain-url", "https://idcs-example.identity.oraclecloud.com")
    rotation_vault.seed("_rotation-key-oci-client-id", "client-123")
    rotation_vault.seed("_rotation-key-oci-client-secret", "OLD_SECRET")
    rotation_vault.seed("_rotation-key-oci-app-id", "app-1")


class TestCreateOciRotationKey:
    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "_oci_ensure_scim_app_credentials", autospec=True)
    @pytest.mark.usefixtures("fake_vault")
    def test_ensures_both_leaf_identities_and_scim_credentials(self, mock_ensure_scim, mock_ensure_leaf, mock_auth):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")

        oci_bootstrap.create_oci_rotation_key(admin_email="you@example.com")

        assert mock_ensure_leaf.call_count == 2
        leaves_seen = {call.args[5] for call in mock_ensure_leaf.call_args_list}
        assert leaves_seen == {"write", "read"}
        mock_ensure_scim.assert_called_once()

    @patch.object(oci_bootstrap, "oci_scim_access_token", return_value="tok", autospec=True)
    def test_scim_credentials_already_cached_skips_prompting(self, mock_token, rotation_vault, capsys):
        seed_scim_app_credentials(rotation_vault)
        with patch("builtins.input", autospec=True) as mock_input:
            oci_bootstrap._oci_ensure_scim_app_credentials()
        mock_input.assert_not_called()
        mock_token.assert_not_called()
        assert "already cached, skipping" in capsys.readouterr().out
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "OLD_SECRET"

    @patch.object(oci_bootstrap, "identity_domains_client_for_token", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", return_value="tok", autospec=True)
    def test_first_run_prompts_verifies_and_caches(self, mock_token, mock_client_factory, rotation_vault, identity_domains_client):
        client = mock_client_factory.return_value = identity_domains_client
        client.list_apps.return_value = apps_response("app-1")

        with (
            patch("builtins.input", autospec=True, side_effect=["https://idcs-example.identity.oraclecloud.com/", "client-123"]),
            patch("getpass.getpass", return_value="the-secret", autospec=True),
        ):
            oci_bootstrap._oci_ensure_scim_app_credentials()

        # Trailing slash stripped, matching oci_scim.py's own convention.
        assert rotation_vault.get("_rotation-key-oci-domain-url") == "https://idcs-example.identity.oraclecloud.com"
        assert rotation_vault.get("_rotation-key-oci-client-id") == "client-123"
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "the-secret"
        assert rotation_vault.get("_rotation-key-oci-app-id") == "app-1"
        assert rotation_vault.get("_rotation-key-oci-created-at") is not None
        mock_client_factory.assert_called_once_with("https://idcs-example.identity.oraclecloud.com", "tok")

    @patch.object(oci_bootstrap, "identity_domains_client_for_token", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", return_value="tok", autospec=True)
    def test_app_not_found_raises_before_caching_anything(self, mock_token, mock_client_factory, rotation_vault, identity_domains_client):
        client = mock_client_factory.return_value = identity_domains_client
        client.list_apps.return_value = apps_response()

        with (
            patch("builtins.input", autospec=True, side_effect=["https://idcs-example.identity.oraclecloud.com", "client-123"]),
            patch("getpass.getpass", return_value="the-secret", autospec=True),
            pytest.raises(RuntimeError),
        ):
            oci_bootstrap._oci_ensure_scim_app_credentials()

        assert rotation_vault.get("_rotation-key-oci-domain-url") is None


class TestRotateOciRotationKey:
    @pytest.fixture(autouse=True)
    def _seeded(self, rotation_vault):
        seed_scim_app_credentials(rotation_vault)

    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", autospec=True)
    def test_reverifies_leaf_identities_before_touching_the_secret(self, mock_token, mock_ensure_leaf, mock_auth, session_class):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")
        mock_token.side_effect = ["old-tok", "new-tok"]
        order: list[str] = []
        mock_ensure_leaf.side_effect = lambda *args, **kwargs: order.append("ensure_leaf")
        session = session_class.return_value

        def regenerate(*args, **kwargs):
            order.append("regenerate")
            return response(201, {"clientSecret": "NEW_SECRET"})

        session.post.side_effect = regenerate

        oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert order == ["ensure_leaf", "ensure_leaf", "regenerate"]

    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", side_effect=oci_bootstrap.requests.HTTPError("401 invalid_client"), autospec=True)
    def test_old_secret_auth_failure_stops_before_any_regenerate_call(self, mock_token, mock_ensure_leaf, mock_auth, rotation_vault, session_class):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")

        ok = oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert not ok
        session_class.return_value.post.assert_not_called()
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "OLD_SECRET"

    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", return_value="old-tok", autospec=True)
    def test_regenerate_failure_leaves_old_secret_untouched(self, mock_token, mock_ensure_leaf, mock_auth, rotation_vault, session_class):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")
        session = session_class.return_value
        session.post.return_value = response(403, text="insufficient_scope")

        ok = oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert not ok
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "OLD_SECRET"

    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", autospec=True)
    def test_verification_failure_still_caches_the_new_secret(self, mock_token, mock_ensure_leaf, mock_auth, rotation_vault, session_class):
        """The safety property that matters most here: once regenerate
        succeeds, the OLD secret is already gone - a failed verification
        round-trip must not throw away the only copy of the new one."""
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")
        mock_token.side_effect = ["old-tok", oci_bootstrap.requests.HTTPError("network blip")]
        session = session_class.return_value
        session.post.return_value = response(201, {"clientSecret": "NEW_SECRET"})

        ok = oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert not ok
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "NEW_SECRET"

    @pytest.mark.parametrize(
        "failure",
        [
            pytest.param(hvac.exceptions.VaultDown("sealed"), id="vault-down"),
            pytest.param(requests.ConnectionError("connection reset"), id="connection-reset"),
        ],
    )
    @patch.object(oci_bootstrap.time, "sleep", autospec=True)
    @patch.object(oci_bootstrap, "write_secret", autospec=True)
    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", autospec=True)
    def test_a_failed_cache_write_is_retried_and_the_rotation_completes(
        self, mock_token, mock_ensure_leaf, mock_auth, mock_write, mock_sleep, failure, session_class
    ):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")
        mock_token.side_effect = ["old-tok", "new-tok"]
        mock_write.side_effect = [failure, None, None]
        session_class.return_value.post.return_value = response(201, {"clientSecret": "NEW_SECRET"})

        ok = oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert ok
        assert mock_write.call_args_list[:2] == [call("_rotation-key-oci-client-secret", "NEW_SECRET")] * 2
        mock_sleep.assert_called_once_with(oci_bootstrap._CACHE_WRITE_RETRY_SECONDS)

    @patch.object(oci_bootstrap.time, "sleep", autospec=True)
    @patch.object(oci_bootstrap, "write_secret", autospec=True)
    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", autospec=True)
    def test_a_timestamp_write_that_never_succeeds_warns_and_still_verifies_the_secret(
        self, mock_token, mock_ensure_leaf, mock_auth, mock_write, mock_sleep, session_class, capsys
    ):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")
        mock_token.side_effect = ["old-tok", "new-tok"]
        mock_write.side_effect = [None] + [hvac.exceptions.VaultDown("sealed")] * oci_bootstrap._CACHE_WRITE_ATTEMPTS
        session_class.return_value.post.return_value = response(201, {"clientSecret": "NEW_SECRET"})

        ok = oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert ok
        assert mock_token.call_count == 2
        err = capsys.readouterr().err
        assert "rotation timestamp could not be cached" in err
        assert "NEW_SECRET" not in err

    @patch.object(oci_bootstrap.time, "sleep", autospec=True)
    @patch.object(oci_bootstrap, "write_secret", autospec=True)
    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", autospec=True)
    def test_a_cache_write_that_never_succeeds_fails_the_rotation_with_recovery_steps(
        self, mock_token, mock_ensure_leaf, mock_auth, mock_write, mock_sleep, session_class, capsys
    ):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")
        mock_token.return_value = "old-tok"
        mock_write.side_effect = hvac.exceptions.VaultDown("sealed")
        session_class.return_value.post.return_value = response(201, {"clientSecret": "NEW_SECRET"})

        ok = oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert not ok
        assert mock_write.call_args_list == [call("_rotation-key-oci-client-secret", "NEW_SECRET")] * oci_bootstrap._CACHE_WRITE_ATTEMPTS
        assert mock_sleep.call_args_list == [call(oci_bootstrap._CACHE_WRITE_RETRY_SECONDS)] * (oci_bootstrap._CACHE_WRITE_ATTEMPTS - 1)
        mock_token.assert_called_once()
        err = capsys.readouterr().err
        assert "OLD secret is already invalidated" in err
        assert "Regenerate button" in err
        assert "NEW_SECRET" not in err

    @patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True)
    @patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", autospec=True)
    def test_full_success_caches_new_secret_and_updates_timestamp(self, mock_token, mock_ensure_leaf, mock_auth, rotation_vault, session_class):
        mock_auth.return_value = (MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "us-ashburn-1")
        mock_token.side_effect = ["old-tok", "new-tok"]
        session = session_class.return_value
        session.post.return_value = response(201, {"clientSecret": "NEW_SECRET"})
        rotation_vault.seed("_rotation-key-oci-created-at", "2020-01-01T00:00:00+00:00")

        ok = oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert ok
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "NEW_SECRET"
        assert rotation_vault.get("_rotation-key-oci-created-at") != "2020-01-01T00:00:00+00:00"
        sent_body = session.post.call_args.kwargs["json"]
        assert sent_body["appId"] == "app-1"


def read_post_is_write_post(ensure) -> bool:
    """Both leaves are handed the same `post` and `put`."""
    write, read = ensure.call_args_list
    return write.args[2] is read.args[2] and write.args[3] is read.args[3]


class TestRotateOciRotationKeyCalls:
    """What the rotation sends and says at each step, with the leaf identities and token exchange replaced."""

    ENDPOINT = "https://identity.example"
    TENANCY = "ocid1.tenancy.oc1..t"

    @pytest.fixture(autouse=True)
    def _seeded(self, rotation_vault):
        seed_scim_app_credentials(rotation_vault)

    @pytest.fixture
    def signer(self):
        return MagicMock(name="signer")

    @pytest.fixture
    def leaf(self, signer):
        with (
            patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True) as auth,
            patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True) as ensure,
        ):
            auth.return_value = (signer, self.ENDPOINT, self.TENANCY, "us-ashburn-1")
            yield ensure

    @pytest.fixture
    def token(self):
        with patch.object(oci_bootstrap, "oci_scim_access_token", autospec=True) as token:
            token.side_effect = ["old-tok", "new-tok"]
            yield token

    @pytest.fixture
    def sessions(self, monkeypatch):
        """The signed identity session and the SCIM session are separate objects, in the order the rotation opens them."""
        sessions = SimpleNamespace(oci=stubbed_session(), scim=stubbed_session())
        monkeypatch.setattr(requests, "Session", create_autospec(requests.Session, side_effect=[sessions.oci, sessions.scim]))
        sessions.scim.post.return_value = response(201, {"clientSecret": "NEW_SECRET"})
        return sessions

    @pytest.fixture
    def session(self, sessions):
        return sessions.scim

    def test_each_leaf_is_ensured_with_its_permissions_and_the_admins_email(self, leaf, token, sessions, signer):
        oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        write, read = leaf.call_args_list
        assert write.args[0] is read.args[0] is sessions.oci
        assert write.args[1] == read.args[1] == self.ENDPOINT
        assert write.args[2:4] == read.args[2:4]
        assert write.args[4:] == (self.TENANCY, "write", ["OBJECT_INSPECT", "OBJECT_CREATE", "OBJECT_OVERWRITE"], "you@example.com")
        assert read.args[4:] == (self.TENANCY, "read", ["OBJECT_INSPECT", "OBJECT_READ"], "you@example.com")

    def test_the_identity_calls_are_signed_and_sent_as_json_to_the_regional_endpoint(self, leaf, token, sessions, signer):
        session = sessions.oci
        oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")
        post, put = leaf.call_args_list[0].args[2:4]
        session.post.return_value = response(200, {"id": "x"})
        session.put.return_value = response(200, {"id": "y"})

        assert post("/20160918/users", {"name": "n"}) == {"id": "x"}
        assert put("/20160918/groups/g", {"d": 1}) == {"id": "y"}

        session.post.assert_called_once_with(f"{self.ENDPOINT}/20160918/users", json={"name": "n"})
        session.put.assert_called_once_with(f"{self.ENDPOINT}/20160918/groups/g", json={"d": 1})
        assert session.auth is signer
        assert session.headers["Content-Type"] == "application/json"
        assert read_post_is_write_post(leaf)

    def test_a_put_with_no_body_answers_an_empty_dict_and_a_refusal_is_raised(self, leaf, token, sessions):
        session = sessions.oci
        oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")
        post, put = leaf.call_args_list[0].args[2:4]
        session.put.return_value = response(204, text="")
        session.post.return_value = response(500, text="boom")

        assert put("/p", {}) == {}
        with pytest.raises(requests.HTTPError):
            post("/p", {})

    def test_the_secret_is_regenerated_for_the_app_with_the_old_tokens_bearer(self, leaf, token, session):
        oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        session.post.assert_called_once_with(
            "https://idcs-example.identity.oraclecloud.com/admin/v1/AppClientSecretRegenerator",
            json={"schemas": [oci_bootstrap.APP_CLIENT_SECRET_REGENERATOR_SCHEMA], "appId": "app-1"},
        )
        assert session.headers["Authorization"] == "Bearer old-tok"
        assert session.headers["Content-Type"] == "application/scim+json"

    def test_the_old_secret_is_exchanged_first_and_the_new_one_afterwards(self, leaf, token, session):
        oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        domain = "https://idcs-example.identity.oraclecloud.com"
        assert token.call_args_list == [call(domain, "client-123", "OLD_SECRET"), call(domain, "client-123", "NEW_SECRET")]

    @pytest.mark.parametrize("status", [200, 201])
    def test_either_success_status_is_accepted(self, leaf, token, session, status):
        session.post.return_value = response(status, {"clientSecret": "NEW_SECRET"})

        assert oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

    @pytest.mark.parametrize("status", [202, 204, 400, 500])
    def test_any_other_status_fails_and_says_it_and_what_oci_answered(self, leaf, token, session, status, capsys, rotation_vault):
        session.post.return_value = response(status, text="insufficient_scope")

        assert not oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        err = capsys.readouterr().err
        assert f"regenerating the app's client secret failed ({status} insufficient_scope)" in err
        assert "the OLD secret is untouched" in err
        assert token.call_count == 1

    @pytest.mark.parametrize("body", [{}, {"clientSecret": ""}, {"clientSecret": None}])
    def test_a_reply_with_no_secret_fails_and_caches_nothing(self, leaf, token, session, body, capsys, rotation_vault):
        session.post.return_value = response(201, body)

        assert not oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert "returned no clientSecret" in capsys.readouterr().err
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "OLD_SECRET"

    def test_an_old_secret_that_cannot_authenticate_says_why_on_stderr(self, leaf, session, capsys):
        with patch.object(oci_bootstrap, "oci_scim_access_token", side_effect=KeyError("access_token"), autospec=True):
            assert not oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        err = capsys.readouterr().err
        assert "authenticating with the current cached secret failed ('access_token')" in err
        assert "Regenerate button" in err

    def test_a_new_secret_that_cannot_be_exchanged_says_so_and_keeps_it(self, leaf, session, capsys, rotation_vault):
        with patch.object(oci_bootstrap, "oci_scim_access_token", side_effect=["old-tok", requests.ConnectionError("reset")], autospec=True):
            assert not oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert "new secret is cached, but verifying it with a fresh token exchange failed (reset)" in capsys.readouterr().err
        assert rotation_vault.get("_rotation-key-oci-client-secret") == "NEW_SECRET"

    def test_success_is_announced_on_stdout_and_stamps_the_time(self, leaf, token, session, capsys, rotation_vault):
        assert oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

        assert "rotation credential (Confidential Application client secret) regenerated and verified" in capsys.readouterr().out
        assert rotation_vault.get("_rotation-key-oci-created-at")


class TestCreateOciRotationKeyCalls:
    ENDPOINT = "https://identity.example"
    TENANCY = "ocid1.tenancy.oc1..t"

    @pytest.fixture
    def signer(self):
        return MagicMock(name="signer")

    @pytest.fixture
    def leaf(self, signer):
        with (
            patch.object(oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True) as auth,
            patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True) as ensure,
            patch.object(oci_bootstrap, "_oci_ensure_scim_app_credentials", autospec=True),
        ):
            auth.return_value = (signer, self.ENDPOINT, self.TENANCY, "us-ashburn-1")
            yield ensure

    def test_each_leaf_is_ensured_with_its_permissions_and_the_admins_email(self, leaf, session_class):
        oci_bootstrap.create_oci_rotation_key(admin_email="you@example.com")

        write, read = leaf.call_args_list
        assert write.args[0] is read.args[0] is session_class.return_value
        assert write.args[1] == read.args[1] == self.ENDPOINT
        assert write.args[2:4] == read.args[2:4]
        assert write.args[4:] == (self.TENANCY, "write", ["OBJECT_INSPECT", "OBJECT_CREATE", "OBJECT_OVERWRITE"], "you@example.com")
        assert read.args[4:] == (self.TENANCY, "read", ["OBJECT_INSPECT", "OBJECT_READ"], "you@example.com")

    def test_the_identity_calls_are_signed_and_sent_as_json_to_the_regional_endpoint(self, leaf, session_class, signer):
        session = session_class.return_value
        oci_bootstrap.create_oci_rotation_key(admin_email="you@example.com")
        post, put = leaf.call_args_list[0].args[2:4]
        session.post.return_value = response(200, {"id": "x"})
        session.put.return_value = response(200, {"id": "y"})

        assert post("/users", {"name": "n"}) == {"id": "x"}
        assert put("/groups/g", {"d": 1}) == {"id": "y"}

        session.post.assert_called_once_with(f"{self.ENDPOINT}/users", json={"name": "n"})
        session.put.assert_called_once_with(f"{self.ENDPOINT}/groups/g", json={"d": 1})
        assert session.auth is signer
        assert session.headers["Content-Type"] == "application/json"

    def test_a_put_with_no_body_answers_an_empty_dict_and_a_refusal_is_raised(self, leaf, session_class):
        session = session_class.return_value
        oci_bootstrap.create_oci_rotation_key(admin_email="you@example.com")
        post, put = leaf.call_args_list[0].args[2:4]
        session.put.return_value = response(204, text="")
        session.post.return_value = response(500, text="boom")

        assert put("/p", {}) == {}
        with pytest.raises(requests.HTTPError):
            post("/p", {})


class TestScimAppCredentials:
    DOMAIN = "https://idcs-example.identity.oraclecloud.com"

    def test_the_prompt_says_which_app_to_register_and_reads_the_three_values(self, capsys):
        with (
            patch("builtins.input", autospec=True, side_effect=[f"  {self.DOMAIN}/  ", "  client-123 "]) as ask,
            patch("getpass.getpass", return_value="the-secret", autospec=True) as hidden,
        ):
            values = oci_bootstrap._prompt_oci_scim_app_credentials()

        assert values == (self.DOMAIN, "client-123", "the-secret")
        assert [c.args[0] for c in ask.call_args_list] == ["Domain URL (e.g. https://idcs-xxxx.identity.oraclecloud.com): ", "Client ID: "]
        hidden.assert_called_once_with("Client Secret (hidden): ")
        out = capsys.readouterr().out
        assert f"'{oci_bootstrap.OCI_SCIM_APP_DISPLAY_NAME}'" in out
        assert "User Administrator" in out

    def test_the_app_is_looked_up_by_its_display_name_and_the_first_match_wins(self, identity_domains_client):
        identity_domains_client.list_apps.return_value = apps_response("app-1", "app-2")

        assert oci_bootstrap._find_app_id(identity_domains_client, "my-app") == "app-1"

        identity_domains_client.list_apps.assert_called_once_with(filter='displayName eq "my-app"')

    def test_a_missing_app_is_named_in_the_error(self, identity_domains_client):
        identity_domains_client.list_apps.return_value = apps_response()

        with pytest.raises(RuntimeError, match=r"displayName='my-app' - register it in Console first"):
            oci_bootstrap._find_app_id(identity_domains_client, "my-app")

    @pytest.mark.parametrize("missing", ["domain-url", "client-id", "client-secret", "app-id"])
    @patch.object(oci_bootstrap, "identity_domains_client_for_token", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", return_value="tok", autospec=True)
    def test_any_one_missing_secret_prompts_for_all(self, mock_token, mock_client_factory, rotation_vault, identity_domains_client, missing):
        seed_scim_app_credentials(rotation_vault)
        rotation_vault.delete(f"_rotation-key-oci-{missing}")
        identity_domains_client.list_apps.return_value = apps_response("app-9")
        mock_client_factory.return_value = identity_domains_client

        with (
            patch("builtins.input", autospec=True, side_effect=[self.DOMAIN, "client-new"]),
            patch("getpass.getpass", return_value="new-secret", autospec=True),
        ):
            oci_bootstrap._oci_ensure_scim_app_credentials()

        assert rotation_vault.get("_rotation-key-oci-client-id") == "client-new"
        assert rotation_vault.get("_rotation-key-oci-app-id") == "app-9"

    @patch.object(oci_bootstrap, "identity_domains_client_for_token", autospec=True)
    @patch.object(oci_bootstrap, "oci_scim_access_token", return_value="tok", autospec=True)
    def test_the_credentials_are_exchanged_for_a_token_before_anything_is_cached_and_the_result_is_said(
        self, mock_token, mock_client_factory, rotation_vault, identity_domains_client, capsys
    ):
        mock_client_factory.return_value = identity_domains_client
        identity_domains_client.list_apps.return_value = apps_response("app-1")

        with (
            patch("builtins.input", autospec=True, side_effect=[self.DOMAIN, "client-123"]),
            patch("getpass.getpass", return_value="the-secret", autospec=True),
        ):
            oci_bootstrap._oci_ensure_scim_app_credentials()

        mock_token.assert_called_once_with(self.DOMAIN, "client-123", "the-secret")
        identity_domains_client.list_apps.assert_called_once_with(filter=f'displayName eq "{oci_bootstrap.OCI_SCIM_APP_DISPLAY_NAME}"')
        assert capsys.readouterr().out.endswith("oci: SCIM app credentials verified and cached\n")

    def test_credentials_already_cached_say_so_on_stdout(self, rotation_vault, capsys):
        seed_scim_app_credentials(rotation_vault)

        oci_bootstrap._oci_ensure_scim_app_credentials()

        assert capsys.readouterr().out == "oci: SCIM app credentials already cached, skipping\n"

    @patch.object(oci_bootstrap, "oci_scim_access_token", side_effect=requests.HTTPError("401"), autospec=True)
    def test_credentials_that_cannot_get_a_token_are_not_cached(self, mock_token, rotation_vault):
        with (
            patch("builtins.input", autospec=True, side_effect=[self.DOMAIN, "client-123"]),
            patch("getpass.getpass", return_value="typo", autospec=True),
            pytest.raises(requests.HTTPError),
        ):
            oci_bootstrap._oci_ensure_scim_app_credentials()

        assert rotation_vault.get("_rotation-key-oci-client-secret") is None


class TestWriteWithRetry:
    @patch.object(oci_bootstrap.time, "sleep", autospec=True)
    @patch.object(oci_bootstrap, "write_secret", autospec=True)
    def test_each_failed_attempt_is_numbered_on_stderr_without_the_value(self, mock_write, mock_sleep, capsys):
        mock_write.side_effect = [hvac.exceptions.VaultDown("sealed"), requests.ConnectionError("reset"), None]

        assert oci_bootstrap._write_with_retry("some-name", "VALUE")

        err = capsys.readouterr().err
        assert "oci: caching some-name failed, attempt 1 of 3 (VaultDown)" in err
        assert "oci: caching some-name failed, attempt 2 of 3 (ConnectionError)" in err
        assert "VALUE" not in err
        assert mock_sleep.call_count == 2

    @patch.object(oci_bootstrap.time, "sleep", autospec=True)
    @patch.object(oci_bootstrap, "write_secret", autospec=True)
    def test_after_the_last_attempt_it_gives_up_without_a_further_pause(self, mock_write, mock_sleep):
        mock_write.side_effect = hvac.exceptions.VaultDown("sealed")

        assert not oci_bootstrap._write_with_retry("n", "v")

        assert mock_write.call_count == oci_bootstrap._CACHE_WRITE_ATTEMPTS
        assert mock_sleep.call_count == oci_bootstrap._CACHE_WRITE_ATTEMPTS - 1


def test_a_rotation_without_the_apps_id_stops_and_says_which_command_registers_it(rotation_vault, session_class, capsys):
    seed_scim_app_credentials(rotation_vault)
    rotation_vault.delete("_rotation-key-oci-app-id")

    with (
        patch.object(
            oci_bootstrap, "oci_master_auth_and_endpoint", autospec=True, return_value=(MagicMock(), "https://identity.example", "ocid1.tenancy.oc1..t", "r")
        ),
        patch.object(oci_bootstrap, "oci_ensure_leaf_identity", autospec=True),
        pytest.raises(SystemExit) as stopped,
    ):
        oci_bootstrap.rotate_oci_rotation_key(admin_email="you@example.com")

    assert stopped.value.code == 1
    assert "Run: python3 -m cloud_credentials.create_rotation_keys --provider oci" in capsys.readouterr().err
