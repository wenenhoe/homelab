"""Unit tests for cloud_credentials.leaf_keys.r2.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from _responses import response
from cloud_credentials.expiry import QUARTERLY_DAYS
from cloud_credentials.leaf_keys import r2


class TestR2RotationToken:
    """Covers caching the R2 admin token — the actual change requested:
    stop re-prompting for a value that was always the same human-created
    Console token."""

    def test_prompts_and_caches_when_nothing_cached(self, vault):
        with patch.object(r2.getpass, "getpass", return_value="cf-token-value", autospec=True) as mock_prompt:
            token = r2.r2_rotation_token()
        mock_prompt.assert_called_once()
        assert token == "cf-token-value"
        assert vault.get("_rotation-key-cloudflare-r2-token", category="rotation") == "cf-token-value"

    def test_uses_cache_without_prompting_on_subsequent_calls(self, vault):
        vault.seed("_rotation-key-cloudflare-r2-token", "cached-token-value", category="rotation")
        with patch.object(r2.getpass, "getpass", autospec=True) as mock_prompt:
            token = r2.r2_rotation_token()
        mock_prompt.assert_not_called()
        assert token == "cached-token-value"


def _permission_groups_response():
    return response(
        json_body={
            "success": True,
            "result": [
                {"name": "Workers R2 Storage Bucket Item Write", "id": "grp-write"},
                {"name": "Workers R2 Storage Bucket Item Read", "id": "grp-read"},
            ],
        }
    )


def _create_token_response(token_id, token_value):
    return response(json_body={"success": True, "result": {"id": token_id, "value": token_value}})


class TestR2Rotation:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-cloudflare-r2-token", "admin-token", category="rotation")
        vault.seed("cloudflare-r2-account-id", "acct123")
        vault.seed("cloudflare-r2-write-access-key", "OLD_TOKEN_ID")
        vault.seed("cloudflare-r2-write-secret-key", "old_secret_hash")

    @patch.object(r2, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_successful_rotation_deletes_old_token_and_caches_new_one(self, mock_verify, vault, session_class):
        session = session_class.return_value
        session.get.return_value = _permission_groups_response()
        session.post.return_value = _create_token_response("NEW_TOKEN_ID", "new-token-value")
        session.delete.return_value = response(json_body={"success": True})

        ok = r2.rotate_r2(["write"])

        assert ok
        mock_verify.assert_called_once_with(
            "NEW_TOKEN_ID",
            hashlib.sha256(b"new-token-value").hexdigest(),
            "https://acct123.r2.cloudflarestorage.com",
            "auto",
            r2.R2_BUCKET,
            "write",
        )
        session.delete.assert_called_once()
        assert "OLD_TOKEN_ID" in session.delete.call_args.args[0]
        assert vault.get("cloudflare-r2-write-access-key") == "NEW_TOKEN_ID"
        # Every new leaf token must request native expiry (see ADR 0109)
        create_call = session.post.call_args
        expires_on = create_call.kwargs["json"]["expires_on"]
        assert re.search(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", expires_on)
        days_out = (datetime.strptime(expires_on, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) - datetime.now(UTC)).days
        assert days_out == QUARTERLY_DAYS - 1  # -1: truncated days, not a bug in the code under test

    @pytest.mark.parametrize(("leaf", "group_id"), [pytest.param("write", "grp-write", id="write"), pytest.param("read", "grp-read", id="read")])
    @patch.object(r2, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_each_leaf_is_minted_with_its_own_permission_group(self, _mock_verify, leaf, group_id, vault, session_class):
        vault.seed(f"cloudflare-r2-{leaf}-access-key", "OLD_TOKEN_ID")
        session = session_class.return_value
        session.get.return_value = _permission_groups_response()
        session.post.return_value = _create_token_response("NEW_TOKEN_ID", "new-token-value")
        session.delete.return_value = response(json_body={"success": True})

        assert r2.rotate_r2([leaf])

        policy = session.post.call_args.kwargs["json"]["policies"][0]
        assert policy["permission_groups"] == [{"id": group_id}]

    @patch.object(r2, "verify_leaf_via_rclone", return_value=(False, "denied"), autospec=True)
    def test_failed_verification_leaves_old_token_untouched(self, mock_verify, vault, session_class):
        session = session_class.return_value
        session.get.return_value = _permission_groups_response()
        session.post.return_value = _create_token_response("NEW_TOKEN_ID", "new-token-value")

        ok = r2.rotate_r2(["write"])

        assert not ok
        session.delete.assert_not_called()
        assert vault.get("cloudflare-r2-write-access-key") == "OLD_TOKEN_ID"


class TestR2Primitives:
    def test_permission_groups_are_returned_by_name(self, http_session):
        http_session.get.return_value = _permission_groups_response()

        groups = r2.r2_permission_group_ids(http_session, "acct123")

        assert groups == {"Workers R2 Storage Bucket Item Write": "grp-write", "Workers R2 Storage Bucket Item Read": "grp-read"}
        assert "acct123/tokens/permission_groups" in http_session.get.call_args.args[0]

    def test_a_failed_listing_stops_with_what_cloudflare_said(self, http_session, capsys):
        http_session.get.return_value = response(403, {"success": False, "errors": [{"code": 9109}]})

        with pytest.raises(SystemExit) as raised:
            r2.r2_permission_group_ids(http_session, "acct123")

        assert raised.value.code == 1
        assert capsys.readouterr().err == "r2: listing permission groups failed: [{'code': 9109}]\n"

    def test_a_missing_permission_group_stops_and_lists_the_ones_offered(self, http_session, capsys):
        with pytest.raises(SystemExit) as raised:
            r2.r2_create_leaf_token(http_session, "acct123", {"Other B": "b", "Other A": "a"}, "write")

        assert raised.value.code == 1
        err = capsys.readouterr().err
        assert "no permission group named" in err
        assert "Available account-scoped permission groups: Other A, Other B" in err
        http_session.post.assert_not_called()

    def test_a_token_is_limited_to_one_bucket_and_named_for_its_leaf(self, http_session):
        http_session.post.return_value = _create_token_response("ID", "value")
        groups = {"Workers R2 Storage Bucket Item Read": "grp-read"}

        r2.r2_create_leaf_token(http_session, "acct123", groups, "read")

        sent = http_session.post.call_args.kwargs["json"]
        assert sent["name"] == "homelab-cloud-sync-r2-read"
        assert sent["policies"][0]["resources"] == {f"com.cloudflare.edge.r2.bucket.acct123_default_{r2.R2_BUCKET}": "*"}
        assert "expires_on" in sent

    def test_another_bucket_name_and_no_expiry_can_be_asked_for(self, http_session):
        http_session.post.return_value = _create_token_response("ID", "value")
        groups = {"Workers R2 Storage Bucket Item Read": "grp-read"}

        r2.r2_create_leaf_token(http_session, "acct123", groups, "read", bucket="other", token_name="custom-name", native_expiry=False)

        sent = http_session.post.call_args.kwargs["json"]
        assert sent["name"] == "custom-name"
        assert list(sent["policies"][0]["resources"]) == ["com.cloudflare.edge.r2.bucket.acct123_default_other"]
        assert "expires_on" not in sent

    def test_a_refused_creation_stops_with_cloudflares_errors(self, http_session, capsys):
        http_session.post.return_value = response(400, {"success": False, "errors": ["bad policy"]})
        groups = {"Workers R2 Storage Bucket Item Write": "grp-write"}

        with pytest.raises(SystemExit):
            r2.r2_create_leaf_token(http_session, "acct123", groups, "write")

        assert capsys.readouterr().err == "r2 write: token creation failed: ['bad policy']\n"

    def test_a_refused_delete_raises_with_the_errors(self, http_session):
        http_session.delete.return_value = response(403, {"success": False, "errors": ["denied"]})

        with pytest.raises(RuntimeError, match=r"delete failed: \['denied'\]"):
            r2.r2_delete_token(http_session, "acct123", "tok")

        assert http_session.delete.call_args.args[0].endswith("/accounts/acct123/tokens/tok")


class TestCreateR2:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-cloudflare-r2-token", "admin-token", category="rotation")
        vault.seed("cloudflare-r2-account-id", "acct123")

    @pytest.fixture
    def session(self, session_class):
        session = session_class.return_value
        session.get.return_value = _permission_groups_response()
        session.post.side_effect = lambda url, json: _create_token_response(f"ID-{json['name']}", f"value-{json['name']}")
        return session

    def test_with_both_leaves_cached_nothing_is_created(self, vault, session_class, capsys):
        for leaf in ("write", "read"):
            vault.seed(f"cloudflare-r2-{leaf}-access-key", "a")
            vault.seed(f"cloudflare-r2-{leaf}-secret-key", "s")

        r2.create_r2()

        session_class.assert_not_called()
        assert capsys.readouterr().out == "r2: both credentials already cached, skipping\n"

    def test_a_fresh_run_caches_each_id_and_the_hash_of_the_token_as_its_secret(self, vault, session, capsys):
        r2.create_r2()

        assert session.headers["Authorization"] == "Bearer admin-token"
        for leaf in ("write", "read"):
            name = f"homelab-cloud-sync-r2-{leaf}"
            assert vault.get(f"cloudflare-r2-{leaf}-access-key") == f"ID-{name}"
            assert vault.get(f"cloudflare-r2-{leaf}-secret-key") == hashlib.sha256(f"value-{name}".encode()).hexdigest()
        assert capsys.readouterr().out == "r2 write: cached\nr2 read: cached\n"

    def test_a_leaf_that_is_cached_is_left_alone_while_the_other_is_created(self, vault, session):
        vault.seed("cloudflare-r2-write-access-key", "a")
        vault.seed("cloudflare-r2-write-secret-key", "s")

        r2.create_r2()

        assert [call.kwargs["json"]["name"] for call in session.post.call_args_list] == ["homelab-cloud-sync-r2-read"]
        assert vault.get("cloudflare-r2-write-access-key") == "a"


class TestRotateR2Reports:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-cloudflare-r2-token", "admin-token", category="rotation")
        vault.seed("cloudflare-r2-account-id", "acct123")
        vault.seed("cloudflare-r2-write-access-key", "OLD_WRITE")
        vault.seed("cloudflare-r2-read-access-key", "OLD_READ")

    @pytest.fixture
    def session(self, session_class):
        session = session_class.return_value
        session.get.return_value = _permission_groups_response()
        session.post.side_effect = lambda url, json: _create_token_response(f"NEW_{json['name'].rsplit('-', 1)[1].upper()}", "value")
        session.delete.return_value = response(json_body={"success": True})
        return session

    @patch.object(r2, "verify_leaf_via_rclone", side_effect=[(False, "denied"), (True, "ok")], autospec=True)
    def test_a_leaf_that_fails_verification_does_not_stop_the_next_one(self, _verify, session, vault, capsys):
        assert not r2.rotate_r2(["write", "read"])

        assert vault.get("cloudflare-r2-write-access-key") == "OLD_WRITE"
        assert vault.get("cloudflare-r2-read-access-key") == "NEW_READ"
        err = capsys.readouterr().err
        assert "r2 write: new token NEW_WRITE failed verification (denied). Old token OLD_WRITE left untouched and still in use;" in err
        assert "delete NEW_WRITE by hand" in err

    @patch.object(r2, "verify_leaf_via_rclone", return_value=(False, "denied"), autospec=True)
    def test_a_leaf_with_no_cached_token_says_so_when_verification_fails(self, _verify, session, vault, capsys):
        vault.delete("cloudflare-r2-read-access-key")

        r2.rotate_r2(["read"])

        assert "Old token (none cached) left untouched" in capsys.readouterr().err

    @patch.object(r2, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_a_failed_revoke_is_named_on_stderr_and_the_next_leaf_is_still_rotated(self, _verify, session, vault, capsys):
        session.delete.side_effect = [response(403, {"success": False, "errors": ["denied"]}), response(json_body={"success": True})]

        assert r2.rotate_r2(["write", "read"])

        assert vault.get("cloudflare-r2-read-access-key") == "NEW_READ"
        captured = capsys.readouterr()
        assert "r2 write: new token cached, but revoking old token OLD_WRITE failed (delete failed: ['denied'])" in captured.err
        assert "r2 read: old token OLD_READ revoked" in captured.out

    @pytest.mark.parametrize("cached", ["write", "read"])
    @pytest.mark.parametrize("half", ["access-key", "secret-key"])
    def test_a_leaf_with_only_one_half_cached_is_created_again_by_create_r2(self, session, vault, cached, half):
        other = "read" if cached == "write" else "write"
        vault.delete("cloudflare-r2-write-access-key")
        vault.delete("cloudflare-r2-read-access-key")
        vault.seed(f"cloudflare-r2-{other}-access-key", "a")
        vault.seed(f"cloudflare-r2-{other}-secret-key", "s")
        vault.seed(f"cloudflare-r2-{cached}-{half}", "half")

        r2.create_r2()

        assert [call.kwargs["json"]["name"] for call in session.post.call_args_list] == [f"homelab-cloud-sync-r2-{cached}"]
