"""Unit tests for filter_plugins/seed_state.py.

`seed_tree_digest` is a pure function, so it is imported directly rather than
through an Ansible run. The entries have the shape `ansible.builtin.find` returns
for `file_type: any`, `hidden: true` and `get_checksum: true`.
"""

from __future__ import annotations

import pytest
import seed_state
from ansible.errors import AnsibleFilterError

ROOT = "/opt/stacks/app/_staging/data"


def file(name, checksum="c1", mode="0644", uid=1000, gid=1000):
    return {"path": f"{ROOT}/{name}", "isdir": False, "isreg": True, "mode": mode, "uid": uid, "gid": gid, "checksum": checksum}


def directory(name, mode="0755", uid=1000, gid=1000):
    return {"path": f"{ROOT}/{name}", "isdir": True, "isreg": False, "mode": mode, "uid": uid, "gid": gid}


def digest(*entries, root=ROOT):
    return seed_state.seed_tree_digest(list(entries), root)


def test_digest_is_a_sha256_hex():
    assert len(digest(file("a"))) == 64


def test_digest_does_not_depend_on_the_order_find_lists_entries():
    assert digest(file("a"), file("b", "c2"), directory("d")) == digest(directory("d"), file("b", "c2"), file("a"))


def test_digest_does_not_depend_on_where_the_tree_is():
    moved = {**file("a"), "path": "/elsewhere/a"}
    assert digest(file("a")) == seed_state.seed_tree_digest([moved], "/elsewhere/")


def test_empty_tree_has_a_digest_that_differs_from_a_tree_with_a_file():
    assert digest() != digest(file("a"))


@pytest.mark.parametrize(
    "changed",
    [
        pytest.param(file("a", checksum="c2"), id="content"),
        pytest.param(file("a", mode="0600"), id="mode"),
        pytest.param(file("a", uid=0), id="owner"),
        pytest.param(file("a", gid=0), id="group"),
        pytest.param(file("b"), id="name"),
    ],
)
def test_digest_changes_with_what_cp_a_would_copy(changed):
    assert digest(changed) != digest(file("a"))


def test_digest_changes_with_a_directory_setgid_bit():
    assert digest(directory("d", mode="2775")) != digest(directory("d", mode="0775"))


def test_digest_tells_an_empty_directory_from_nothing():
    assert digest(directory("d")) != digest()


def test_file_and_directory_of_one_name_differ():
    assert digest(directory("a")) != digest(file("a"))


@pytest.mark.parametrize(
    ("entries", "match"),
    [
        pytest.param([{**file("a"), "checksum": None}], "no checksum", id="missing checksum"),
        pytest.param([{"path": f"{ROOT}/l", "isdir": False, "isreg": False, "mode": "0777", "uid": 0, "gid": 0}], "neither a file nor a directory", id="link"),
        pytest.param([{**file("a"), "path": "/other/a"}], "not under", id="outside the root"),
        pytest.param("not a list", "expected the 'files' list", id="wrong type"),
    ],
)
def test_digest_refuses_what_it_cannot_place(entries, match):
    with pytest.raises(AnsibleFilterError, match=match):
        seed_state.seed_tree_digest(entries, ROOT)
