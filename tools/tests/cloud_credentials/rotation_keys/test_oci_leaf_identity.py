"""Unit tests for oci_bootstrap.oci_ensure_leaf_identity: what it creates, what it skips once the leaf is cached, and that the policy is
always brought up to date.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest
from _responses import response
from cloud_credentials.rotation_keys import oci_bootstrap
from requests import HTTPError

TENANCY = "ocid1.tenancy.oc1..t"
ENDPOINT = "https://iaas.example"


def conflict() -> HTTPError:
    return HTTPError("409", response=response(409))


def server_error() -> HTTPError:
    return HTTPError("500", response=response(500))


def post_double(handlers: dict):
    """A `post(path, body)` that returns, or raises, what `handlers` holds for the path; the calls it gets are `.calls`."""

    def post(path, body):
        post.calls.append((path, body))
        outcome = handlers[path]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    post.calls = []
    return post


@pytest.fixture
def put():
    return create_autospec(lambda path, body: None)


class TestFirstRun:
    @pytest.fixture
    def post(self):
        return post_double(
            {
                "/20160918/users": {"id": "user-1"},
                "/20160918/groups": {"id": "group-1"},
                "/20160918/userGroupMemberships": {},
                "/20160918/policies": {},
            }
        )

    def test_it_creates_the_user_and_the_group_adds_one_to_the_other_and_sets_the_policy(self, http_session, post, put, rotation_vault):
        user = oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE"], "me@example.com")

        assert user == "user-1"
        assert [path for path, _ in post.calls] == ["/20160918/users", "/20160918/groups", "/20160918/userGroupMemberships", "/20160918/policies"]
        assert dict(post.calls)["/20160918/userGroupMemberships"] == {"userId": "user-1", "groupId": "group-1"}
        put.assert_not_called()

    def test_the_policy_names_the_group_the_bucket_and_each_permission(self, http_session, post, put, rotation_vault):
        oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "read", ["OBJECT_READ", "OBJECT_INSPECT"], "me@example.com")

        policy = dict(post.calls)["/20160918/policies"]
        assert policy["compartmentId"] == TENANCY
        assert policy["name"] == "homelab-cloud-sync-read"
        assert policy["statements"] == [
            "Allow group id group-1 to manage objects in tenancy where all "
            f"{{target.bucket.name='{oci_bootstrap.OCI_BUCKET}', any {{request.permission='OBJECT_READ', request.permission='OBJECT_INSPECT'}}}}"
        ]

    def test_the_user_ocid_is_cached_for_the_leaf_and_returned(self, http_session, post, put, rotation_vault):
        oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE"], "me@example.com")

        assert rotation_vault.get("_oci-leaf-user-ocid-write") == "user-1"
        assert rotation_vault.get("_oci-leaf-user-ocid-read") is None

    def test_a_user_with_the_same_name_is_found_again_rather_than_created_twice(self, http_session, post, put, rotation_vault):
        post = post_double(
            {"/20160918/users": conflict(), "/20160918/groups": {"id": "group-1"}, "/20160918/userGroupMemberships": {}, "/20160918/policies": {}}
        )
        http_session.get.return_value = response(json_body=[{"id": "existing-user"}])

        assert (
            oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE"], "me@example.com") == "existing-user"
        )

        assert dict(post.calls)["/20160918/userGroupMemberships"]["userId"] == "existing-user"

    def test_a_user_already_in_its_group_is_not_an_error(self, http_session, put, rotation_vault, capsys):
        post = post_double(
            {"/20160918/users": {"id": "user-1"}, "/20160918/groups": {"id": "group-1"}, "/20160918/userGroupMemberships": conflict(), "/20160918/policies": {}}
        )

        assert oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE"], "me@example.com") == "user-1"

        assert "oci: homelab-cloud-sync-write is already a member of its group, skipping" in capsys.readouterr().err
        assert rotation_vault.get("_oci-leaf-user-ocid-write") == "user-1"

    def test_any_other_failure_adding_the_membership_stops_the_run_and_caches_nothing(self, http_session, put, rotation_vault):
        post = post_double({"/20160918/users": {"id": "user-1"}, "/20160918/groups": {"id": "group-1"}, "/20160918/userGroupMemberships": server_error()})

        with pytest.raises(HTTPError):
            oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE"], "me@example.com")

        assert rotation_vault.get("_oci-leaf-user-ocid-write") is None


class TestRerun:
    @pytest.fixture(autouse=True)
    def _cached(self, rotation_vault):
        rotation_vault.seed("_oci-leaf-user-ocid-write", "cached-user")

    def test_a_cached_leaf_creates_no_user_and_no_membership_but_still_sets_the_policy(self, http_session, put, rotation_vault):
        http_session.get.return_value = response(json_body=[{"id": "group-1"}])
        post = post_double({"/20160918/policies": {}})

        user = oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE"], "me@example.com")

        assert user == "cached-user"
        assert [path for path, _ in post.calls] == ["/20160918/policies"]
        assert "group-1" in post.calls[0][1]["statements"][0]

    def test_an_existing_policy_is_updated_with_the_current_permissions(self, http_session, put, rotation_vault, capsys):
        http_session.get.side_effect = [response(json_body=[{"id": "group-1"}]), response(json_body=[{"id": "policy-1"}])]
        post = post_double({"/20160918/policies": conflict()})

        oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE", "OBJECT_OVERWRITE"], "me@example.com")

        put.assert_called_once()
        path, body = put.call_args.args
        assert path == "/20160918/policies/policy-1"
        assert "request.permission='OBJECT_OVERWRITE'" in body["statements"][0]
        assert "oci: policy homelab-cloud-sync-write already exists, updating its statements" in capsys.readouterr().err

    def test_a_policy_failure_other_than_a_conflict_stops_the_run(self, http_session, put, rotation_vault):
        http_session.get.return_value = response(json_body=[{"id": "group-1"}])
        post = post_double({"/20160918/policies": server_error()})

        with pytest.raises(HTTPError):
            oci_bootstrap.oci_ensure_leaf_identity(http_session, ENDPOINT, post, put, TENANCY, "write", ["OBJECT_CREATE"], "me@example.com")

        put.assert_not_called()
