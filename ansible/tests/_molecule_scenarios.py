"""The walk over the Molecule scenarios' files that the static tests of `ansible/roles/*/molecule/` share.

A static test over the scenarios reads their YAML as text-valued YAML, visits every mapping at any depth, takes only
regular files, and reports a file that does not parse by name instead of skipping it. Those rules live here once so a
fix to one reaches every such test.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import jinja2
import yaml

ROLES = Path(__file__).resolve().parents[1] / "roles"


class _TaskLoader(yaml.SafeLoader):
    """Reads a task file as text-valued YAML: a tag such as `!vault` keeps its scalar and is not a parse error."""


_TaskLoader.add_multi_constructor("!", lambda loader, suffix, node: loader.construct_scalar(node))


def load_yaml(text: str):
    """`text` as YAML, tags ignored; `_TaskLoader` is a `SafeLoader`, so no object is built."""
    return yaml.load(text, Loader=_TaskLoader)  # noqa: S506


def mappings(node) -> Iterator[dict]:
    """Every mapping in a parsed file, at any depth, so `block`, `rescue`, `always`, plays and `vars` are all reached."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from mappings(value)
    elif isinstance(node, list):
        for item in node:
            yield from mappings(item)


def regular_files(*patterns: str, skip_names: tuple[str, ...] = ()) -> list[Path]:
    """The regular files under the roles that match, symlinks left out: a symlinked fixture is a production or
    shared file that is held where it lives, and a symlinked directory would list its files twice."""
    found = []
    for directory, _, names in os.walk(ROLES, followlinks=False):
        for name in names:
            path = Path(directory) / name
            if path.is_symlink() or name in skip_names:
                continue
            if any(path.match(pattern) for pattern in patterns):
                found.append(path)
    return sorted(found)


def display_name(path: Path) -> str:
    """`path` as the repo-relative text a failure line starts with, or its bare name outside the checkout."""
    return str(path.relative_to(ROLES.parent)) if path.is_relative_to(ROLES.parent) else path.name


def file_violations(path: Path, check: Callable[[str], list[str]]) -> list[str]:
    """`check` over one file, as lines that name it. A file that does not parse is a violation, not a skip."""
    name = display_name(path)
    try:
        return [f"{name}: {line}" for line in check(path.read_text())]
    except (yaml.YAMLError, jinja2.TemplateSyntaxError) as error:
        return [f"{name}: does not parse ({type(error).__name__})"]
