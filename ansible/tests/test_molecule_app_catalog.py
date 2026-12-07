"""A Molecule scenario for an app that has a production counterpart takes its `app_catalog` entry from the real catalog.

A scenario that types `caddy: {}` or a copy of `bind9`'s volumes into a literal `app_catalog:` mapping tests a stand-in
that drifts from `ansible/inventory/group_vars/all/app_catalog.yaml`: the entry the role reads in production changes and
the scenario keeps passing on the old one. docs/topics/testing/molecule-fixtures.md ("`app_catalog` entries") has a
scenario extract the entry with `lookup('file', ...)` and add its fixture-only apps with `combine`, so a literal mapping
may name only apps the real catalog does not have, and so may the dict a `combine` adds. This module finds every
`app_catalog` in the scenarios' own YAML (playbooks, task files, `host_vars` and `group_vars`; the fixtures under
`files/` are not read) and fails for each app in it that is in the real catalog and typed by hand: a key of a literal
mapping, or a key of a dict literal passed to `combine` in a Jinja expression. `EXCEPTIONS` names the ones a scenario
keeps, each with its reason.

An app taken from the real catalog by selecting it (`selectattr('key', 'in', [...])`) is not typed by hand and is not
flagged. A `combine` key that is not a string constant cannot be judged and is skipped.
"""

from __future__ import annotations

from pathlib import Path

import jinja2
import pytest
from _molecule_scenarios import ROLES, display_name, file_violations, load_yaml, mappings, regular_files
from jinja2 import nodes
from utils.app_catalog import load_catalog

REAL_APPS = frozenset(load_catalog())

# (scenario file relative to `ansible/roles`, app) -> why the scenario keeps its own entry. An exception that no longer
# names a hand-typed entry fails `test_every_exception_still_names_a_hand_typed_entry`.
EXCEPTIONS: dict[tuple[str, str], str] = {
    (
        "caddy_cert_expiry/molecule/no_routed_apps/converge.yml",
        "caddy",
    ): "an empty stub: the scenario tests the role's guard, which stops the role before it reads an entry, so a real entry adds nothing the guard reads",
    (
        "caddy_cert_expiry/molecule/no_routed_apps/converge.yml",
        "beszel-agent",
    ): "an empty stub, for the same reason as `caddy` there: the guard stops the role before it reads an entry",
}


def scenario_files() -> list[Path]:
    """The scenarios' YAML that can hold a catalog: playbooks, task files, `host_vars` and `group_vars`.

    The depths stop above `files/<dir>/<app>/`, so a fixture is not read, and `molecule.yml` is skipped.
    """
    patterns = ("*/molecule/*/*.y*ml", "*/molecule/*/*/*.y*ml", "*/molecule/*/*/*/*.y*ml")
    return regular_files(*patterns, skip_names=("molecule.yml", "molecule.yaml"))


def app_catalogs(text: str) -> list:
    """The value of every `app_catalog` key in the file, wherever it sits: a mapping written out, or a Jinja expression."""
    return [node["app_catalog"] for node in mappings(load_yaml(text)) if "app_catalog" in node]


def combined_apps(expression: str) -> set[str]:
    """The string keys of every dict literal a `combine` filter in the Jinja expression is given."""
    tree = jinja2.Environment().parse(expression)  # noqa: S701 - names are parsed, never rendered
    found: set[str] = set()
    for call in tree.find_all(nodes.Filter):
        if call.name != "combine":
            continue
        for argument in call.args:
            if isinstance(argument, nodes.Dict):
                found |= {pair.key.value for pair in argument.items if isinstance(pair.key, nodes.Const) and isinstance(pair.key.value, str)}
    return found


def hand_typed_apps(text: str) -> set[str]:
    """Every app a `app_catalog` in the file has an entry for by hand: a literal mapping's keys and the keys `combine` is given."""
    apps: set[str] = set()
    for value in app_catalogs(text):
        if isinstance(value, dict):
            apps |= set(value)
        elif isinstance(value, str):
            apps |= combined_apps(value)
    return apps


def hand_typed_real_apps(text: str, real: frozenset[str] = REAL_APPS) -> list[str]:
    """The apps of `real` that an `app_catalog` in the file has a hand-typed entry for, once each, sorted."""
    return sorted(hand_typed_apps(text) & real)


def violations(path: Path, exceptions: dict[tuple[str, str], str] = EXCEPTIONS) -> list[str]:
    """The lines for the real apps `path` hand-types an entry for, except those in `exceptions`."""
    relative = path.relative_to(ROLES).as_posix() if path.is_relative_to(ROLES) else path.name

    def check(text: str) -> list[str]:
        return [
            f"hand-types an app_catalog entry for {app}, which the real catalog has: take it from the real catalog with lookup('file', ...)"
            for app in hand_typed_real_apps(text)
            if (relative, app) not in exceptions
        ]

    return file_violations(path, check)


def stale_exceptions(exceptions: dict[tuple[str, str], str], roles: Path = ROLES, real: frozenset[str] = REAL_APPS) -> list[str]:
    """The exceptions whose file is gone or does not parse, whose app left the real catalog, or whose file no longer has a hand-typed entry for it."""
    stale = []
    for relative, app in exceptions:
        path = roles / relative
        if not path.is_file():
            stale.append(f"{display_name(path)}: {app} is excepted but the file is gone")
            continue

        def check(text: str, app: str = app) -> list[str]:
            if app not in real:
                return [f"{app} is excepted but is not in the real catalog"]
            return [] if app in hand_typed_real_apps(text, real) else [f"{app} is excepted but has no hand-typed entry"]

        stale += file_violations(path, check)
    return stale


def test_no_scenario_hand_types_an_entry_for_an_app_the_real_catalog_has():
    files = scenario_files()

    offenders = [line for path in files for line in violations(path)]

    assert offenders == []
    assert REAL_APPS, "the real catalog was read as empty"
    assert files, "no scenario file was found: the search no longer reaches the scenarios"
    texts = [path.read_text() for path in files]
    assert any(isinstance(value, dict) for text in texts for value in app_catalogs(text)), "no scenario has a literal app_catalog"
    assert any(combined_apps(value) for text in texts for value in app_catalogs(text) if isinstance(value, str)), "no scenario combines apps into one"


def test_the_search_reaches_each_depth_of_scenario_file_and_not_the_fixtures():
    found = {path.relative_to(ROLES).as_posix() for path in scenario_files()}

    assert "caddy_cert_expiry/molecule/no_routed_apps/converge.yml" in found  # a playbook beside molecule.yml
    assert "bind9/molecule/default/host_vars/bind9-instance.yaml" in found  # one directory down
    assert "bind9/molecule/secondary/host_vars/bind9-secondary/main.yaml" in found  # two directories down
    assert {relative for relative, _ in EXCEPTIONS} <= found
    assert any(not path.is_symlink() for path in ROLES.glob("*/molecule/*/files/*/*/*.y*ml")), "no fixture YAML exists to be left out"
    assert not [name for name in found if "/files/" in name]
    assert not [name for name in found if name.endswith(("/molecule.yml", "/molecule.yaml"))]


def test_every_exception_still_names_a_hand_typed_entry():
    assert stale_exceptions(EXCEPTIONS) == []


SCENARIO_PLAY = """
- name: Converge
  hosts: all
  vars:
    compose_deploy_dir: /opt/stacks
    app_catalog:
      app_ok_1: {}
      # A comment, as the scenarios write them.
      caddy: {}
      app_fail:
        configs:
          - src: missing.txt.j2
            dest: missing.txt
  tasks: []
"""

HOST_VARS = """
app_catalog:  # noqa: var-naming[no-role-prefix]
  bind9:
    volumes:
      - name: records
"""

EXTRACTED = """
- hosts: all
  vars:
    app_catalog: >-
      {{
        (lookup('file', playbook_dir ~ '/../../../../inventory/group_vars/all/app_catalog.yaml')
         | from_yaml).app_catalog
        | combine({'testapp': {}})
      }}
"""

COMBINED = EXTRACTED.replace("{'testapp': {}}", "{'caddy': {}, 'testapp': {}}")

COMBINED_MULTILINE = """
app_catalog: >-  # noqa: var-naming[no-role-prefix]
  {{
    (lookup('file', playbook_dir ~ '/../../../../inventory/group_vars/all/app_catalog.yaml')
     | from_yaml).app_catalog
    | combine({
        'plain_app': {'volumes': [{'name': 'data'}]},
        'bind9': {'volumes': [{'name': 'records'}]},
      })
  }}
"""

SELECTED = """
- hosts: all
  vars:
    app_catalog: >-
      {{
        (lookup('file', playbook_dir ~ '/../../../../inventory/group_vars/all/app_catalog.yaml')
         | from_yaml).app_catalog
        | dict2items | selectattr('key', 'in', ['caddy']) | list | items2dict
        | combine({'plain_app': {}})
      }}
"""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(SCENARIO_PLAY, ["caddy"], id="play-vars-with-a-real-app-among-fixture-apps"),
        pytest.param(HOST_VARS, ["bind9"], id="top-level-host-vars"),
        pytest.param("- hosts: all\n  vars:\n    app_catalog:\n      app_ok_1: {}\n", [], id="fixture-apps-only"),
        pytest.param(SCENARIO_PLAY.replace("caddy: {}", "caddy: {}\n      bind9: {}"), ["bind9", "caddy"], id="two-real-apps-are-both-named"),
        pytest.param("- hosts: all\n  vars:\n    app_catalog: {}\n", [], id="empty-catalog"),
        pytest.param(EXTRACTED, [], id="extracted-with-only-a-fixture-app-combined"),
        pytest.param(COMBINED, ["caddy"], id="a-real-app-combined-in-as-a-stub"),
        pytest.param(COMBINED_MULTILINE, ["bind9"], id="a-multiline-combine-with-a-trailing-comma"),
        pytest.param(SELECTED, [], id="a-real-app-selected-from-the-catalog-is-not-typed-by-hand"),
        pytest.param(COMBINED.replace("{'caddy': {}, 'testapp': {}}", "other_apps"), [], id="combine-given-a-name-and-not-a-dict-literal"),
        pytest.param(COMBINED.replace("{'caddy': {}, 'testapp': {}}", "{'x' ~ 'y': {}, 'testapp': {}}"), [], id="a-computed-key-cannot-be-judged"),
        pytest.param(
            COMBINED.replace("{'caddy': {}, 'testapp': {}}", "{'x' ~ 'y': {}, 'caddy': {}}"), ["caddy"], id="a-constant-key-after-a-computed-one-is-read"
        ),
        pytest.param(
            COMBINED.replace("combine({'caddy': {}, 'testapp': {}})", "combine(other_apps, {'caddy': {}})"), ["caddy"], id="a-dict-after-a-name-is-read"
        ),
        pytest.param("- hosts: all\n  vars:\n    app_catalog:\n", [], id="an-app_catalog-that-is-neither-a-mapping-nor-a-string"),
        pytest.param("- block:\n    - ansible.builtin.set_fact:\n        app_catalog:\n          caddy: {}\n", ["caddy"], id="inside-a-task-block"),
        pytest.param("- hosts: all\n  vars:\n    other: {caddy: {}}\n", [], id="a-mapping-under-another-name"),
        pytest.param(
            "- hosts: all\n  vars:\n    app_catalog:\n      caddy: {}\n  tasks:\n    - ansible.builtin.set_fact:\n        app_catalog:\n          caddy: {}\n",
            ["caddy"],
            id="the-same-app-in-two-catalogs-is-named-once",
        ),
    ],
)
def test_the_search_matches_a_hand_typed_entry_written_the_way_the_scenarios_write_one(text, expected):
    assert hand_typed_real_apps(text, frozenset({"caddy", "bind9"})) == expected


def test_a_hand_typed_entry_for_a_real_app_fails_naming_the_file_and_the_app(tmp_path):
    scenario = tmp_path / "converge.yml"
    scenario.write_text(SCENARIO_PLAY.replace("caddy: {}", "caddy: {}\n      beszel-hub: {}"))

    found = violations(scenario, {})

    assert all(line.startswith("converge.yml: ") for line in found)
    assert sorted(app for app in ("caddy", "beszel-hub") for line in found if app in line) == ["beszel-hub", "caddy"]


def test_an_exception_excuses_only_its_own_file_and_app(tmp_path):
    scenario = tmp_path / "converge.yml"
    scenario.write_text(SCENARIO_PLAY.replace("caddy: {}", "caddy: {}\n      beszel-hub: {}"))

    excepted = violations(scenario, {("converge.yml", "caddy"): "kept on purpose"})
    other_file = violations(scenario, {("other.yml", "caddy"): "kept on purpose", ("converge.yml", "bind9"): "kept on purpose"})

    assert len(excepted) == 1
    assert "beszel-hub" in excepted[0]
    assert len(other_file) == 2


def test_a_file_that_does_not_parse_fails_by_name_and_is_not_skipped(tmp_path):
    broken = tmp_path / "converge.yml"
    broken.write_text("- name: broken\n  key: [unclosed\n")

    found = violations(broken)

    assert len(found) == 1
    assert found[0].startswith("converge.yml: does not parse")


def test_a_jinja_expression_that_does_not_parse_fails_by_name_and_is_not_skipped(tmp_path):
    broken = tmp_path / "converge.yml"
    broken.write_text(COMBINED.replace("combine({'caddy': {}, 'testapp': {}})", "combine({'caddy': {}"))

    found = violations(broken)

    assert len(found) == 1
    assert found[0].startswith("converge.yml: does not parse")


def test_an_exception_is_stale_when_its_file_entry_or_app_is_gone(tmp_path):
    (tmp_path / "role").mkdir()
    (tmp_path / "role" / "has_entry.yml").write_text(SCENARIO_PLAY)
    (tmp_path / "role" / "no_entry.yml").write_text("- hosts: all\n  vars:\n    app_catalog:\n      app_ok_1: {}\n")
    (tmp_path / "role" / "broken.yml").write_text("- key: [unclosed\n")
    exceptions = {
        ("role/has_entry.yml", "caddy"): "kept",
        ("role/has_entry.yml", "bind9"): "no such entry in the file",
        ("role/has_entry.yml", "app_ok_1"): "an app the real catalog does not have",
        ("role/no_entry.yml", "caddy"): "no such entry in the file",
        ("role/gone.yml", "caddy"): "no such file",
        ("role/broken.yml", "caddy"): "a file that does not parse",
    }

    stale = stale_exceptions(exceptions, roles=tmp_path, real=frozenset({"caddy", "bind9"}))

    assert sorted(line for line in stale if "does not parse" not in line) == [
        "gone.yml: caddy is excepted but the file is gone",
        "has_entry.yml: app_ok_1 is excepted but is not in the real catalog",
        "has_entry.yml: bind9 is excepted but has no hand-typed entry",
        "no_entry.yml: caddy is excepted but has no hand-typed entry",
    ]
    assert [line.startswith("broken.yml: does not parse") for line in stale if "does not parse" in line] == [True]
