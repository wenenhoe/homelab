"""A role that declares its inputs declares them for every entry point it is called at.

Ansible checks a role's `meta/argument_specs.yml` at the entry point being run
and checks nothing at one the file does not name, so a call to `tasks_from:
install.yaml` on a role whose spec has only `main` passes unchecked. This reads
every `include_role`, `import_role`, play `roles:` entry and role dependency in
the tree and requires, for a role that has a spec file, a spec for each entry
point named.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

ANSIBLE_DIR = Path(__file__).resolve().parent.parent
ROLES_DIR = ANSIBLE_DIR / "roles"
ROLE_KEYWORDS = {"include_role", "import_role"}
# Fixtures are data the tests feed to the code, not plays that run. `.ansible` is the gitignored Ansible home, where installed collections carry
# their own test playbooks, some with tags (`!unsafe`) that `yaml.safe_load` cannot read.
SKIPPED_DIRS = {"fixtures", "__pycache__", ".ansible"}


def entry_point(tasks_from: str | None) -> str:
    """The spec name for a `tasks_from` value: the file name without its extension, `main` when absent."""
    if tasks_from is None:
        return "main"
    name = str(tasks_from)
    for extension in (".yaml", ".yml"):
        if name.endswith(extension):
            return name[: -len(extension)]
    return name


def role_calls(node: Any) -> Iterator[tuple[str, str]]:
    """Every (role, entry point) the document at `node` calls, in any task or play nested in it."""
    if isinstance(node, list):
        for item in node:
            yield from role_calls(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            short = str(key).rsplit(".", 1)[-1]
            if short in ROLE_KEYWORDS and isinstance(value, dict):
                yield str(value["name"]), entry_point(value.get("tasks_from"))
            elif key in ("roles", "dependencies") and isinstance(value, list):
                for role in value:
                    yield from _listed_role(role)
            yield from role_calls(value)


def _listed_role(role: Any) -> Iterator[tuple[str, str]]:
    if isinstance(role, str):
        yield role, "main"
    elif isinstance(role, dict):
        name = role.get("role", role.get("name"))
        if name is not None:
            yield str(name), "main"


def spec_entry_points(role: str) -> set[str] | None:
    """The entry points a role's spec file names, or None when the role has no spec file."""
    path = ROLES_DIR / role / "meta" / "argument_specs.yml"
    if not path.is_file():
        return None
    return set(yaml.safe_load(path.read_text())["argument_specs"])


def calls_without_a_spec(calls: dict[tuple[str, str], list[str]], specs: dict[str, set[str] | None]) -> list[str]:
    """One line per call of a role that has a spec file but none for the entry point called."""
    problems = []
    for (role, entry), callers in sorted(calls.items()):
        declared = specs.get(role)
        if declared is not None and entry not in declared:
            problems.append(f"{role}:{entry} (called from {', '.join(sorted(callers))})")
    return problems


def tree_calls() -> dict[tuple[str, str], list[str]]:
    calls: dict[tuple[str, str], list[str]] = {}
    for path in sorted(ANSIBLE_DIR.rglob("*.y*ml")):
        relative = path.relative_to(ANSIBLE_DIR)
        if path.suffix not in (".yaml", ".yml") or SKIPPED_DIRS & set(relative.parts):
            continue
        for call in role_calls(yaml.safe_load(path.read_text())):
            calls.setdefault(call, []).append(str(relative))
    return calls


@pytest.mark.parametrize(
    ("tasks_from", "expected"),
    [
        pytest.param(None, "main", id="absent"),
        pytest.param("install.yaml", "install", id="yaml"),
        pytest.param("install.yml", "install", id="yml"),
        pytest.param("init", "init", id="bare-name"),
    ],
)
def test_entry_point_is_the_task_file_name_without_its_extension(tasks_from, expected):
    assert entry_point(tasks_from) == expected


def test_every_form_of_calling_a_role_is_read():
    play = yaml.safe_load("""
- hosts: all
  roles:
    - alpha
    - role: beta
  tasks:
    - ansible.builtin.include_role: {name: gamma, tasks_from: install.yaml}
    - name: nested
      block:
        - import_role: {name: delta}
- hosts: all
  vars: {name: not_a_role}
""")
    assert sorted(role_calls(play)) == [("alpha", "main"), ("beta", "main"), ("delta", "main"), ("gamma", "install")]


def test_a_call_at_an_entry_point_with_no_spec_is_named_with_its_caller():
    calls = {("compose", "init"): ["playbooks/a.yaml", "roles/b/tasks/main.yaml"], ("compose", "main"): ["playbooks/a.yaml"]}
    specs = {"compose": {"main"}}
    assert calls_without_a_spec(calls, specs) == ["compose:init (called from playbooks/a.yaml, roles/b/tasks/main.yaml)"]


def test_a_role_with_no_spec_file_is_not_judged():
    assert calls_without_a_spec({("apt", "main"): ["playbooks/a.yaml"]}, {"apt": None}) == []


def test_the_ansible_home_is_not_read_for_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "playbooks").mkdir()
    (tmp_path / "playbooks/site.yaml").write_text("- hosts: all\n  roles: [alpha]\n")
    collection = tmp_path / ".ansible/collections/ansible_collections/community/docker/tests"
    collection.mkdir(parents=True)
    (collection / "setup.yml").write_text("- hosts: all\n  vars:\n    foo: !unsafe 'x'\n")
    monkeypatch.setattr("test_role_call_specs.ANSIBLE_DIR", tmp_path)

    assert tree_calls() == {("alpha", "main"): ["playbooks/site.yaml"]}


def test_every_entry_point_called_has_a_spec():
    calls = tree_calls()
    specs = {role: spec_entry_points(role) for role, _ in calls}
    assert calls_without_a_spec(calls, specs) == []
