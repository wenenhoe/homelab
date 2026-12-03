"""Unit tests for cloud_credentials.leaf_keys.oci.

Run via `uv run pytest tools/tests/ -v`. Every OCI Identity Domains
call is mocked at oci_identity_domains_client() (leaf_keys.oci's own
import of it) - nothing here talks to a real tenancy, and nothing here
exercises the SDK's own bearer-token signer or config validation (see
rotation_keys/test_oci_scim.py for that seam).
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from _oci_objects import customer_secret_key, response
from cloud_credentials.leaf_keys import oci


def _scim_key_response(scim_id="NEW_SCIM_ID", access_key="NEW_ACCESS", secret_key="NEW_SECRET"):  # noqa: S107 - test fixture, not a real credential
    return response(customer_secret_key(scim_id, access_key, secret_key))


class TestOciRotation:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-oci-domain-url", "https://idcs-example.identity.oraclecloud.com", category="rotation")
        vault.seed("_rotation-key-oci-client-id", "client-123", category="rotation")
        vault.seed("_rotation-key-oci-client-secret", "shh", category="rotation")
        vault.seed("_oci-leaf-user-ocid-read", "ocid1.user.oc1..readleaf", category="rotation")
        vault.seed("_oci-leaf-user-ocid-write", "ocid1.user.oc1..writeleaf", category="rotation")
        vault.seed("oci-namespace", "mynamespace")
        vault.seed("oci-region", "us-ashburn-1")
        vault.seed("oci-read-access-key", "OLD_ACCESS")
        vault.seed("oci-read-secret-key", "OLD_SECRET")
        vault.seed("oci-read-scim-id", "OLD_SCIM_ID")

    @patch.object(oci, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_successful_rotation_deletes_old_secret_key(self, mock_client_factory, mock_verify, vault, identity_domains_client):
        client = mock_client_factory.return_value = identity_domains_client
        client.create_customer_secret_key.return_value = _scim_key_response()

        ok = oci.rotate_oci(["read"])

        assert ok
        mock_verify.assert_called_once_with(
            "NEW_ACCESS",
            "NEW_SECRET",
            "https://mynamespace.compat.objectstorage.us-ashburn-1.oraclecloud.com",
            "us-ashburn-1",
            oci.OCI_BUCKET,
            "read",
        )
        client.delete_customer_secret_key.assert_called_once_with(customer_secret_key_id="OLD_SCIM_ID")
        assert vault.get("oci-read-access-key") == "NEW_ACCESS"
        assert vault.get("oci-read-secret-key") == "NEW_SECRET"
        assert vault.get("oci-read-scim-id") == "NEW_SCIM_ID"
        # expiresOn is native now (see ADR 0109) - no self-tracked
        # -created-at secret should exist for a SCIM-created key.
        assert vault.get("oci-read-created-at") is None

    @patch.object(oci, "verify_leaf_via_rclone", return_value=(False, "permission denied"), autospec=True)
    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_failed_verification_never_calls_delete(self, mock_client_factory, mock_verify, vault, identity_domains_client):
        client = mock_client_factory.return_value = identity_domains_client
        client.create_customer_secret_key.return_value = _scim_key_response()

        ok = oci.rotate_oci(["read"])

        assert not ok
        client.delete_customer_secret_key.assert_not_called()
        assert vault.get("oci-read-access-key") == "OLD_ACCESS"
        assert vault.get("oci-read-scim-id") == "OLD_SCIM_ID"

    @patch.object(oci, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_revoke_failure_is_reported_not_raised(self, mock_client_factory, mock_verify, vault, identity_domains_client):
        # ServiceError, not requests.HTTPError - the SDK's own error
        # type, since delete_customer_secret_key goes through
        # IdentityDomainsClient.
        client = mock_client_factory.return_value = identity_domains_client
        client.create_customer_secret_key.return_value = _scim_key_response()
        client.delete_customer_secret_key.side_effect = oci.oci.exceptions.ServiceError(409, "Conflict", {}, "already deleted")

        ok = oci.rotate_oci(["read"])

        # The new key is still verified and cached even though revoking
        # the old one failed - same contract as every other provider's
        # rotate_* (verify-then-revoke, revoke failure is a warning).
        assert ok
        assert vault.get("oci-read-access-key") == "NEW_ACCESS"

    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_create_uses_user_ocid_field_not_value(self, mock_client_factory, identity_domains_client):
        client = mock_client_factory.return_value = identity_domains_client
        client.create_customer_secret_key.return_value = _scim_key_response()

        oci.create_oci()

        # Only "write" gets created here - "read" is already fully
        # cached (access-key, secret-key, and scim-id all present, per
        # setUp) so it's correctly skipped.
        create_calls = client.create_customer_secret_key.call_args_list
        assert len(create_calls) == 1
        sent_key = create_calls[0].kwargs["customer_secret_key"]
        assert sent_key.user.ocid == "ocid1.user.oc1..writeleaf"

    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_missing_scim_id_alone_is_not_treated_as_already_done(self, mock_client_factory, vault, identity_domains_client):
        """A leaf cached with its access and secret keys but no scim-id
        (a run that predates this cache key, or an interrupted write)
        is not done. The two-field check this replaced skipped it
        forever, so the scim-id was never backfilled and
        openbao_utils/audit.py reported the key in use as an ORPHAN,
        with nothing to compare it against."""
        vault.seed("oci-write-access-key", "STALE_ACCESS_NO_SCIM_ID")
        vault.seed("oci-write-secret-key", "STALE_SECRET_NO_SCIM_ID")
        # oci-write-scim-id deliberately not seeded.
        client = mock_client_factory.return_value = identity_domains_client
        client.create_customer_secret_key.return_value = _scim_key_response(
            scim_id="BACKFILLED_SCIM_ID",
            access_key="FRESH_ACCESS",
            secret_key="FRESH_SECRET",
        )

        oci.create_oci()

        # "write" was NOT treated as done - a fresh key was created and
        # all three fields are now fully cached together.
        assert vault.get("oci-write-access-key") == "FRESH_ACCESS"
        assert vault.get("oci-write-secret-key") == "FRESH_SECRET"
        assert vault.get("oci-write-scim-id") == "BACKFILLED_SCIM_ID"


class TestRotateOciReports:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-oci-domain-url", "https://idcs-example.identity.oraclecloud.com", category="rotation")
        vault.seed("_rotation-key-oci-client-id", "client-123", category="rotation")
        vault.seed("_rotation-key-oci-client-secret", "shh", category="rotation")
        for leaf in ("read", "write"):
            vault.seed(f"_oci-leaf-user-ocid-{leaf}", f"ocid1.user.oc1..{leaf}leaf", category="rotation")
        vault.seed("oci-namespace", "mynamespace")
        vault.seed("oci-region", "us-ashburn-1")
        vault.seed("oci-write-scim-id", "OLD_WRITE_SCIM")
        vault.seed("oci-write-access-key", "OLD_WRITE")
        vault.seed("oci-read-access-key", "OLD_READ")
        vault.seed("oci-read-scim-id", "OLD_READ_SCIM")

    @pytest.fixture
    def client(self, identity_domains_client):
        with patch.object(oci, "oci_identity_domains_client", autospec=True, return_value=identity_domains_client):
            identity_domains_client.create_customer_secret_key.return_value = _scim_key_response()
            yield identity_domains_client

    @patch.object(oci, "verify_leaf_via_rclone", side_effect=[(False, "denied"), (True, "ok")], autospec=True)
    def test_a_leaf_that_fails_verification_names_the_new_key_and_does_not_stop_the_next(self, _verify, client, vault, capsys):
        assert not oci.rotate_oci(["write", "read"])

        assert vault.get("oci-write-access-key") == "OLD_WRITE"
        assert vault.get("oci-read-access-key") == "NEW_ACCESS"
        err = capsys.readouterr().err
        assert "oci write: new key NEW_SCIM_ID failed verification (denied). Old key OLD_WRITE_SCIM left untouched and still in use;" in err
        assert f"DELETE {client.base_client.endpoint}/admin/v1/CustomerSecretKeys/NEW_SCIM_ID" in err

    @patch.object(oci, "verify_leaf_via_rclone", return_value=(False, "denied"), autospec=True)
    def test_a_leaf_with_no_cached_key_says_so_when_verification_fails(self, _verify, client, vault, capsys):
        vault.delete("oci-read-scim-id")

        oci.rotate_oci(["read"])

        assert "Old key (none cached) left untouched" in capsys.readouterr().err

    @patch.object(oci, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_a_leaf_with_no_cached_key_has_nothing_to_revoke(self, _verify, client, vault, capsys):
        vault.delete("oci-read-scim-id")

        assert oci.rotate_oci(["read"])

        client.delete_customer_secret_key.assert_not_called()
        assert "oci read: rotated and verified" in capsys.readouterr().out

    @patch.object(oci, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_a_failed_revoke_is_named_on_stderr_and_the_next_leaf_is_still_rotated(self, _verify, client, vault, capsys):
        client.delete_customer_secret_key.side_effect = [oci.oci.exceptions.ServiceError(409, "Conflict", {}, "gone"), None]

        assert oci.rotate_oci(["write", "read"])

        captured = capsys.readouterr()
        assert "oci write: new key cached, but revoking old key OLD_WRITE_SCIM failed" in captured.err
        assert "revoke it by hand" in captured.err
        assert "oci read: old key OLD_READ_SCIM revoked" in captured.out
        assert "oci write: rotated and verified" in captured.out
        assert vault.get("oci-write-scim-id") == "NEW_SCIM_ID"

    @patch.object(oci, "verify_leaf_via_rclone", return_value=(True, "ok"), autospec=True)
    def test_each_new_key_is_created_for_its_own_leaf_user_with_a_quarterly_expiry(self, _verify, client):
        oci.rotate_oci(["write", "read"])

        sent = [call.kwargs["customer_secret_key"] for call in client.create_customer_secret_key.call_args_list]
        assert [(key.display_name, key.user.ocid) for key in sent] == [
            ("homelab-cloud-sync-write", "ocid1.user.oc1..writeleaf"),
            ("homelab-cloud-sync-read", "ocid1.user.oc1..readleaf"),
        ]
        assert all(key.schemas == [oci.SCIM_CUSTOMER_SECRET_KEY_SCHEMA] and key.expires_on for key in sent)


class TestCreateOci:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-oci-domain-url", "https://idcs-example.identity.oraclecloud.com", category="rotation")
        vault.seed("_rotation-key-oci-client-id", "client-123", category="rotation")
        vault.seed("_rotation-key-oci-client-secret", "shh", category="rotation")
        for leaf in ("read", "write"):
            vault.seed(f"_oci-leaf-user-ocid-{leaf}", f"ocid1.user.oc1..{leaf}leaf", category="rotation")

    @staticmethod
    def _cache(vault, leaf, *, missing=None):
        for field in ("access-key", "secret-key", "scim-id"):
            if field != missing:
                vault.seed(f"oci-{leaf}-{field}", f"{leaf}-{field}")

    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_both_leaves_cached_creates_nothing_and_says_so(self, factory, vault, capsys):
        self._cache(vault, "write")
        self._cache(vault, "read")

        oci.create_oci()

        factory.assert_not_called()
        assert capsys.readouterr().out == "oci: both credentials already cached, skipping\n"

    @pytest.mark.parametrize("leaf", ["write", "read"])
    @pytest.mark.parametrize("missing", ["access-key", "secret-key", "scim-id"])
    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_a_leaf_missing_any_one_of_its_three_secrets_is_created_again(self, factory, vault, identity_domains_client, leaf, missing):
        other = "read" if leaf == "write" else "write"
        self._cache(vault, other)
        self._cache(vault, leaf, missing=missing)
        client = factory.return_value = identity_domains_client
        client.create_customer_secret_key.return_value = _scim_key_response()

        oci.create_oci()

        [sent] = [call.kwargs["customer_secret_key"] for call in client.create_customer_secret_key.call_args_list]
        assert sent.display_name == f"homelab-cloud-sync-{leaf}"
        assert vault.get(f"oci-{leaf}-access-key") == "NEW_ACCESS"
        assert vault.get(f"oci-{leaf}-secret-key") == "NEW_SECRET"
        assert vault.get(f"oci-{leaf}-scim-id") == "NEW_SCIM_ID"

    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_nothing_cached_creates_both_and_reports_each(self, factory, vault, identity_domains_client, capsys):
        client = factory.return_value = identity_domains_client
        client.create_customer_secret_key.return_value = _scim_key_response()

        oci.create_oci()

        assert client.create_customer_secret_key.call_count == 2
        assert capsys.readouterr().out == "oci write: cached\noci read: cached\n"


class TestMissingSecretsSayHowToGetThem:
    @pytest.fixture(autouse=True)
    def _seeded(self, vault):
        vault.seed("_rotation-key-oci-domain-url", "https://idcs-example.identity.oraclecloud.com", category="rotation")
        vault.seed("_rotation-key-oci-client-id", "client-123", category="rotation")
        vault.seed("_rotation-key-oci-client-secret", "shh", category="rotation")
        vault.seed("oci-namespace", "mynamespace")
        vault.seed("oci-region", "us-ashburn-1")

    @pytest.mark.parametrize("name", ["oci-namespace", "oci-region"])
    @patch.object(oci, "oci_identity_domains_client", autospec=True)
    def test_a_rotation_without_the_namespace_or_region_stops_and_says_where_they_are_set(self, _factory, vault, capsys, name):
        vault.delete(name)

        with pytest.raises(SystemExit) as stopped:
            oci.rotate_oci(["read"])

        assert stopped.value.code == 1
        err = capsys.readouterr().err
        assert name in err
        assert "Set via openbao_utils/bootstrap.py / secret_catalog.yaml." in err

    def test_a_leaf_without_its_user_ocid_is_told_to_run_the_rotation_key_setup(self, capsys):
        with pytest.raises(SystemExit) as stopped:
            oci.oci_leaf_user_id("write")

        assert stopped.value.code == 1
        assert "python3 -m cloud_credentials.create_rotation_keys --provider oci" in capsys.readouterr().err
