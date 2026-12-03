"""Unit tests for cloud_credentials.leaf_keys.b2.

Run via `uv run pytest tools/tests/ -v`. Every B2 call is mocked at
the b2sdk B2Api boundary (docs/decisions/0104-which-client-library-each-external-service-uses/revision-000.md)
- nothing here talks to a real account.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from _b2_objects import application_key, bucket, full_application_key
from b2sdk.v2.exception import NonExistentBucket, Unauthorized
from cloud_credentials.expiry import QUARTERLY_SECONDS
from cloud_credentials.leaf_keys import b2


class TestB2Rotation:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-backblaze-b2-key-id", "rot-id", category="rotation")
        vault.seed("_rotation-key-backblaze-b2-application-key", "rot-key", category="rotation")
        vault.seed("backblaze-b2-region", "us-west-004")
        vault.seed("backblaze-b2-write-access-key", "OLD_ACCESS")
        vault.seed("backblaze-b2-write-secret-key", "OLD_SECRET")

    @patch.object(b2, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    @patch.object(b2, "B2Api", autospec=True)
    def test_successful_rotation_revokes_old_key_and_caches_new_one(self, mock_api_cls, mock_verify, vault, b2_api):
        api = mock_api_cls.return_value = b2_api
        api.get_bucket_by_name.return_value = bucket(api)
        api.create_key.return_value = full_application_key("NEW_ACCESS", "NEW_SECRET")

        ok = b2.rotate_b2(["write"])

        assert ok
        # Region matters, not just endpoint: a missing or wrong region
        # fails with an OCI 403 SignatureDoesNotMatch outside the
        # tenancy's home region — assert the actual call arguments, not
        # just that verify ran.
        mock_verify.assert_called_once_with("NEW_ACCESS", "NEW_SECRET", "https://s3.us-west-004.backblazeb2.com", "us-west-004", b2.B2_BUCKET, "write")
        # The old key's delete call must happen, and only after verify passed.
        api.session.delete_key.assert_called_once_with("OLD_ACCESS")
        assert vault.get("backblaze-b2-write-access-key") == "NEW_ACCESS"
        assert vault.get("backblaze-b2-write-secret-key") == "NEW_SECRET"
        # The actual point of this test: every new leaf key must request
        # native expiry, not just get created.
        assert api.create_key.call_args.kwargs["valid_duration_seconds"] == QUARTERLY_SECONDS

    @patch.object(b2, "verify_leaf_via_rclone", return_value=(False, "auth failed"), autospec=True)
    @patch.object(b2, "B2Api", autospec=True)
    def test_failed_verification_leaves_old_key_untouched(self, mock_api_cls, mock_verify, vault, b2_api):
        api = mock_api_cls.return_value = b2_api
        api.get_bucket_by_name.return_value = bucket(api)
        api.create_key.return_value = full_application_key("NEW_ACCESS", "NEW_SECRET")

        ok = b2.rotate_b2(["write"])

        assert not ok
        api.session.delete_key.assert_not_called()
        # Cache must be untouched — the old, still-valid key stays authoritative.
        assert vault.get("backblaze-b2-write-access-key") == "OLD_ACCESS"
        assert vault.get("backblaze-b2-write-secret-key") == "OLD_SECRET"

    @patch.object(b2, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    @patch.object(b2, "B2Api", autospec=True)
    def test_revoke_failure_is_reported_not_raised(self, mock_api_cls, mock_verify, vault, b2_api):
        api = mock_api_cls.return_value = b2_api
        api.get_bucket_by_name.return_value = bucket(api)
        api.create_key.return_value = full_application_key("NEW_ACCESS", "NEW_SECRET")
        api.session.delete_key.side_effect = Unauthorized("", "unauthorized")

        ok = b2.rotate_b2(["write"])

        # Same contract as OCI/R2's rotate_*: revoke failure is a
        # warning, not a reason to discard an already-verified new key.
        assert ok
        assert vault.get("backblaze-b2-write-access-key") == "NEW_ACCESS"


class TestB2Primitives:
    def test_the_rotation_api_is_authorized_with_the_cached_rotation_key(self, vault):
        vault.seed("_rotation-key-backblaze-b2-key-id", "rot-id", category="rotation")
        vault.seed("_rotation-key-backblaze-b2-application-key", "rot-key", category="rotation")

        with patch.object(b2, "B2Api", autospec=True) as mock_api_cls:
            api = b2.b2_rotation_api()

        mock_api_cls.return_value.authorize_account.assert_called_once_with("production", "rot-id", "rot-key")
        assert api is mock_api_cls.return_value

    def test_a_missing_bucket_stops_with_where_to_create_it(self, b2_api, capsys):
        b2_api.get_bucket_by_name.side_effect = NonExistentBucket("nope")

        with pytest.raises(SystemExit) as raised:
            b2.b2_lookup_bucket_id(b2_api, "wanted-bucket")

        assert raised.value.code == 1
        assert capsys.readouterr().err == "b2: bucket 'wanted-bucket' doesn't exist yet — create it first\n"

    def test_the_bucket_is_looked_up_by_the_name_it_is_given_and_defaults_to_the_sync_bucket(self, b2_api):
        b2_api.get_bucket_by_name.return_value = bucket(b2_api, "bkt-1")

        assert b2.b2_lookup_bucket_id(b2_api) == "bkt-1"
        b2_api.get_bucket_by_name.assert_called_once_with(b2.B2_BUCKET)

    @pytest.mark.parametrize("leaf", ["write", "read"])
    def test_a_leaf_key_is_limited_to_its_capabilities_and_the_bucket_and_expires(self, b2_api, leaf):
        b2_api.create_key.return_value = full_application_key("ID", "SECRET")

        key = b2.b2_create_leaf_key(b2_api, "bkt-1", leaf)

        assert key.id_ == "ID"
        b2_api.create_key.assert_called_once_with(
            capabilities=b2.B2_LEAF_CAPABILITIES[leaf], key_name=f"homelab-cloud-sync-{leaf}", bucket_id="bkt-1", valid_duration_seconds=QUARTERLY_SECONDS
        )

    def test_neither_leaf_may_delete_files_and_only_the_write_leaf_may_write(self):
        assert all("deleteFiles" not in capabilities for capabilities in b2.B2_LEAF_CAPABILITIES.values())
        assert "writeFiles" in b2.B2_LEAF_CAPABILITIES["write"]
        assert "writeFiles" not in b2.B2_LEAF_CAPABILITIES["read"]

    def test_deleting_a_key_names_its_id_to_the_session(self, b2_api):
        b2.b2_delete_key(b2_api, "OLD")

        b2_api.session.delete_key.assert_called_once_with("OLD")

    def test_every_key_on_the_account_is_listed(self, b2_api):
        keys = [application_key("a"), application_key("b", expiration_ms=1.0)]
        b2_api.list_keys.return_value = iter(keys)

        assert b2.b2_list_keys(b2_api) == keys


class TestCreateB2:
    @pytest.fixture
    def api(self, b2_api):
        b2_api.get_bucket_by_name.return_value = bucket(b2_api)
        b2_api.create_key.side_effect = lambda **kwargs: full_application_key(f"ID-{kwargs['key_name']}", f"SECRET-{kwargs['key_name']}")
        with patch.object(b2, "b2_rotation_api", return_value=b2_api, autospec=True):
            yield b2_api

    def test_with_both_leaves_cached_nothing_is_created_and_no_login_is_made(self, vault, capsys):
        for leaf in ("write", "read"):
            vault.seed(f"backblaze-b2-{leaf}-access-key", "a")
            vault.seed(f"backblaze-b2-{leaf}-secret-key", "s")

        with patch.object(b2, "b2_rotation_api", autospec=True) as login:
            b2.create_b2()

        login.assert_not_called()
        assert capsys.readouterr().out == "b2: both credentials already cached, skipping\n"

    def test_a_fresh_run_creates_both_leaves_and_caches_each_id_and_secret(self, api, vault, capsys):
        b2.create_b2()

        assert vault.get("backblaze-b2-write-access-key") == "ID-homelab-cloud-sync-write"
        assert vault.get("backblaze-b2-write-secret-key") == "SECRET-homelab-cloud-sync-write"
        assert vault.get("backblaze-b2-read-access-key") == "ID-homelab-cloud-sync-read"
        assert vault.get("backblaze-b2-read-secret-key") == "SECRET-homelab-cloud-sync-read"
        assert capsys.readouterr().out == "b2 write: cached\nb2 read: cached\n"

    @pytest.mark.parametrize("cached", ["write", "read"])
    @pytest.mark.parametrize("half", ["access-key", "secret-key"])
    def test_a_leaf_with_only_one_half_cached_is_created_again_and_the_other_is_left_alone(self, api, vault, cached, half):
        other = "read" if cached == "write" else "write"
        vault.seed(f"backblaze-b2-{other}-access-key", "a")
        vault.seed(f"backblaze-b2-{other}-secret-key", "s")
        vault.seed(f"backblaze-b2-{cached}-{half}", "half")

        b2.create_b2()

        assert [call.kwargs["key_name"] for call in api.create_key.call_args_list] == [f"homelab-cloud-sync-{cached}"]
        assert vault.get(f"backblaze-b2-{other}-access-key") == "a"

    def test_a_leaf_already_cached_is_left_alone_while_the_other_is_created(self, api, vault):
        vault.seed("backblaze-b2-write-access-key", "a")
        vault.seed("backblaze-b2-write-secret-key", "s")

        b2.create_b2()

        assert [call.kwargs["key_name"] for call in api.create_key.call_args_list] == ["homelab-cloud-sync-read"]
        assert vault.get("backblaze-b2-write-access-key") == "a"


class TestRotateB2Reports:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-backblaze-b2-key-id", "rot-id", category="rotation")
        vault.seed("_rotation-key-backblaze-b2-application-key", "rot-key", category="rotation")
        vault.seed("backblaze-b2-region", "us-west-004")
        vault.seed("backblaze-b2-write-access-key", "OLD_WRITE")
        vault.seed("backblaze-b2-read-access-key", "OLD_READ")

    @pytest.fixture
    def api(self, b2_api):
        b2_api.get_bucket_by_name.return_value = bucket(b2_api)
        b2_api.create_key.side_effect = lambda **kwargs: full_application_key(f"NEW_{kwargs['key_name'].rsplit('-', 1)[1].upper()}", "SECRET")
        with patch.object(b2, "b2_rotation_api", return_value=b2_api, autospec=True):
            yield b2_api

    @patch.object(b2, "verify_leaf_via_rclone", side_effect=[(False, "denied"), (True, "ok")], autospec=True)
    def test_a_leaf_that_fails_verification_does_not_stop_the_next_one(self, _verify, api, vault, capsys):
        assert not b2.rotate_b2(["write", "read"])

        assert vault.get("backblaze-b2-write-access-key") == "OLD_WRITE"
        assert vault.get("backblaze-b2-read-access-key") == "NEW_READ"
        err = capsys.readouterr().err
        assert "b2 write: new key NEW_WRITE failed verification (denied). Old key OLD_WRITE left untouched and still in use;" in err
        assert "revoke NEW_WRITE by hand" in err

    @patch.object(b2, "verify_leaf_via_rclone", return_value=(False, "denied"), autospec=True)
    def test_a_leaf_with_no_cached_key_says_so_when_verification_fails(self, _verify, api, vault, capsys):
        vault.delete("backblaze-b2-read-access-key")

        b2.rotate_b2(["read"])

        assert "Old key (none cached) left untouched" in capsys.readouterr().err

    @patch.object(b2, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_a_failed_revoke_is_named_on_stderr_and_the_next_leaf_is_still_rotated(self, _verify, api, vault, capsys):
        api.session.delete_key.side_effect = [Unauthorized("", "denied"), None]

        assert b2.rotate_b2(["write", "read"])

        assert vault.get("backblaze-b2-read-access-key") == "NEW_READ"
        captured = capsys.readouterr()
        assert "b2 write: new key cached, but revoking old key OLD_WRITE failed" in captured.err
        assert "b2 read: old key OLD_READ revoked" in captured.out
        assert "b2 write: rotated and verified" in captured.out

    @patch.object(b2, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_it_verifies_each_new_key_against_the_regions_endpoint_and_the_bucket(self, mock_verify, api, vault):
        b2.rotate_b2(["read"])

        mock_verify.assert_called_once_with("NEW_READ", "SECRET", "https://s3.us-west-004.backblazeb2.com", "us-west-004", b2.B2_BUCKET, "read")
