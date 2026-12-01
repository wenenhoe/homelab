"""An input name declared in more than one role spec keeps one type.

Inventory variables are global names several roles read (`compose_deploy_dir`,
`host_domain`), and a spec cannot share a fragment with another, so each role
declares them again. Two roles that declare one name with different types
disagree about what the inventory holds, and one of them refuses a value the
other accepts.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLES_DIR = Path(__file__).resolve().parent.parent / "roles"


def declared_types(specs: dict[str, dict[str, Any]]) -> dict[str, dict[tuple[str, str | None], list[str]]]:
    """Per option name, each (type, element type) it is declared with and where.

    `specs` maps a spec file's role to its `argument_specs` document. A place is
    `role:entry point`.
    """
    seen: dict[str, dict[tuple[str, str | None], list[str]]] = defaultdict(lambda: defaultdict(list))
    for role, entries in specs.items():
        for entry, spec in entries.items():
            for name, option in spec.get("options", {}).items():
                kind = (option.get("type", "str"), option.get("elements"))
                seen[name][kind].append(f"{role}:{entry}")
    return seen


def conflicts(specs: dict[str, dict[str, Any]]) -> list[str]:
    """One line per option name declared with more than one type, naming where each is declared."""
    lines = []
    for name, kinds in sorted(declared_types(specs).items()):
        if len(kinds) > 1:
            where = "; ".join(
                f"{kind[0]}{f' of {kind[1]}' if kind[1] else ''} in {', '.join(places)}"
                for kind, places in sorted(kinds.items(), key=lambda item: str(item[0]))
            )
            lines.append(f"{name}: {where}")
    return lines


def tree_specs() -> dict[str, dict[str, Any]]:
    return {path.parent.parent.name: yaml.safe_load(path.read_text())["argument_specs"] for path in sorted(ROLES_DIR.glob("*/meta/argument_specs.yml"))}


@pytest.mark.parametrize(
    ("specs", "expected"),
    [
        pytest.param(
            {"a": {"main": {"options": {"x": {"type": "str"}}}}, "b": {"main": {"options": {"x": {"type": "str"}}}}},
            [],
            id="same-type",
        ),
        pytest.param(
            {"a": {"main": {"options": {"x": {"type": "str"}}}}, "b": {"install": {"options": {"x": {"type": "int"}}}}},
            ["x: int in b:install; str in a:main"],
            id="different-type",
        ),
        pytest.param(
            {
                "a": {"main": {"options": {"x": {"type": "list", "elements": "str"}}}},
                "b": {"main": {"options": {"x": {"type": "list", "elements": "dict"}}}},
            },
            ["x: list of dict in b:main; list of str in a:main"],
            id="different-elements",
        ),
        pytest.param(
            {"a": {"main": {"options": {"x": {}}}}, "b": {"main": {"options": {"x": {"type": "str"}}}}},
            [],
            id="type-defaults-to-str",
        ),
    ],
)
def test_a_name_declared_with_two_types_is_named_with_where(specs, expected):
    assert conflicts(specs) == expected


def test_every_shared_name_keeps_one_type():
    assert conflicts(tree_specs()) == []
