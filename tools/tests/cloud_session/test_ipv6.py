"""The edits for a kernel without IPv6 apply to the repository as it is, each once, and only the roles that need them get them."""

from __future__ import annotations

from pathlib import Path

import pytest
from cloud_session import ipv6

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_every_edit_finds_its_text_once_in_the_checkout(subtests: pytest.Subtests) -> None:
    for edit in ipv6.EDITS:
        with subtests.test(path=edit.path, old=edit.old):
            assert (REPO_ROOT / edit.path).read_text().count(edit.old) == 1


def test_applying_every_edit_to_the_checkout_leaves_no_ipv6_key_where_one_was_set(tmp_path: Path) -> None:
    for edit in ipv6.EDITS:
        target = tmp_path / edit.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((REPO_ROOT / edit.path).read_text())

    ipv6.apply(tmp_path, [])

    sysctl_files = {edit.path for edit in ipv6.EDITS if edit.why == ipv6.SYSCTL}
    assert [path for path in sorted(sysctl_files) if "net.ipv6" in (tmp_path / path).read_text()] == []


def original() -> dict[str, str]:
    """Each edited file as a stand-in: the text of all the edits that name it, one after the other."""
    files: dict[str, str] = {}
    for edit in ipv6.EDITS:
        files[edit.path] = files.get(edit.path, "") + edit.old
    return {path: text + "rest of the file\n" for path, text in files.items()}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for path, text in original().items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    return tmp_path


BACKUP_AGENT = {"ansible/roles/backup_agent/files/docker-api-rules.cfg"}


@pytest.mark.parametrize(
    ("roles", "changed"),
    [
        pytest.param(["backup_agent"], BACKUP_AGENT, id="one role"),
        pytest.param(["backup_agent", "nothing_else"], BACKUP_AGENT, id="a name that is no role"),
        pytest.param([], {edit.path for edit in ipv6.EDITS}, id="none named"),
        pytest.param(["compose"], set(), id="a role that needs none"),
    ],
)
def test_a_role_gets_only_the_edits_made_for_it(tree: Path, roles: list[str], changed: set[str]) -> None:
    applied = ipv6.apply(tree, roles)

    differing = {path for path, text in original().items() if (tree / path).read_text() != text}
    assert (differing, {edit.path for edit in applied}) == (changed, changed)


def test_two_edits_to_one_file_are_both_made(tree: Path) -> None:
    ipv6.apply(tree, ["tailscale_node"])

    text = (tree / "ansible/roles/tailscale_node/molecule/client_node/prepare.yml").read_text()
    assert [edit.old in text for edit in ipv6.EDITS if edit.path.endswith("client_node/prepare.yml")] == [False, False]


@pytest.mark.parametrize(
    ("text", "found"),
    [pytest.param("nothing here\n", 0, id="missing"), pytest.param(None, 2, id="twice")],
)
def test_an_edit_that_does_not_find_its_text_once_changes_nothing_and_names_its_file(tree: Path, text: str | None, found: int) -> None:
    lldap = ipv6.EDITS[0]
    target = tree / lldap.path
    target.write_text(text if text is not None else lldap.old + lldap.old)
    other = tree / ipv6.EDITS[3].path
    before = other.read_text()

    with pytest.raises(RuntimeError, match=rf"{lldap.path}: expected its text to occur once, found {found}"):
        ipv6.apply(tree, [])

    assert other.read_text() == before
