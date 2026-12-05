#!/usr/bin/env python3
"""Checks that every pre-commit hook the config runs is pinned to content a commit names.

A tag is a name its publisher can point at other code, so a hook run on an unchanged
commit could run different code (ADR 0096). The config fails when:

- a hook repository's `rev:` is not a full 40-character commit SHA followed by the
  release tag in a comment (`rev: <sha> # v6.0.0`), which Renovate moves as a pair;
- a docker hook (`language: docker_image`, or an id ending in `-docker`) has no `entry`
  naming its image as `name:tag@sha256:<digest>`, since the hook repository's own
  manifest names an image by a tag or by none;
- an `additional_dependencies` entry has no exact version (`name==1.2.3`, or
  `name@1.2.3` for a Node package).

`local` and `meta` repositories have no `rev:` and are held to the last rule only.
The config is read by line, since this runs on a `python3` with nothing installed:
a repository starts at `  - repo:`, a hook at `      - id:`, and a hook's keys at
eight spaces, which is how the file is written. A config with no hook repository
fails, so a changed layout cannot pass as clean.

Usage (from tools/): python3 -m ci.gates.hook_pins [CONFIG]
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG = ".config/.pre-commit-config.yaml"

_REPO = re.compile(r"^  - repo: (\S+)\s*$")
_REV = re.compile(r"^    rev: (.*?)\s*$")
_HOOK = re.compile(r"^      - id: (\S+)\s*$")
_KEY = re.compile(r"^        ([A-Za-z_]+):\s*(.*?)\s*$")
_ITEM = re.compile(r"^          - (.*?)\s*$")
_PINNED_REV = re.compile(r"[0-9a-f]{40} +# +\S+")
_PINNED_IMAGE = re.compile(r"[^\s@:]+(?::[0-9]+)?(?:/[^\s@:]+)*:[^\s@]+@sha256:[0-9a-f]{64}")
_PYTHON_PIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9,._-]+\])?==[0-9][A-Za-z0-9.!+_-]*")
_NODE_PIN = re.compile(r"(?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9][A-Za-z0-9._-]*@[0-9][A-Za-z0-9.+_-]*")


@dataclass
class Hook:
    id: str
    line: int
    keys: dict[str, str] = field(default_factory=dict)
    dependencies: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class Repo:
    url: str
    line: int
    rev: str | None = None
    rev_line: int = 0
    hooks: list[Hook] = field(default_factory=list)


def _unquote(value: str) -> str:
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'" else value


def parse(text: str) -> list[Repo]:
    repos: list[Repo] = []
    collecting = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        if found := _REPO.match(line):
            repos.append(Repo(found[1], number))
            collecting = False
        elif not repos:
            continue
        elif found := _REV.match(line):
            repos[-1].rev, repos[-1].rev_line = found[1], number
        elif found := _HOOK.match(line):
            repos[-1].hooks.append(Hook(found[1], number))
            collecting = False
        elif not repos[-1].hooks:
            continue
        elif found := _ITEM.match(line):
            if collecting:
                repos[-1].hooks[-1].dependencies.append((_unquote(found[1]), number))
        elif found := _KEY.match(line):
            hook = repos[-1].hooks[-1]
            key, value = found[1], found[2]
            hook.keys[key] = _unquote(value)
            collecting = key == "additional_dependencies" and not value
            if key == "additional_dependencies" and value.startswith("["):
                hook.dependencies += [(_unquote(item.strip()), number) for item in value.strip("[]").split(",") if item.strip()]
    return repos


def _is_docker_hook(hook: Hook) -> bool:
    return hook.keys.get("language") == "docker_image" or hook.id.endswith("-docker")


def check(text: str) -> list[str]:
    """Every hook the config runs that is not pinned, one line each with where it is."""
    repos = parse(text)
    if not repos:
        return [f"{CONFIG} names no hook repository, so nothing was checked"]
    errors: list[str] = []
    for repo in repos:
        if repo.url not in {"local", "meta"} and not (repo.rev and _PINNED_REV.fullmatch(repo.rev)):
            errors.append(
                f"{CONFIG}:{repo.rev_line or repo.line}: {repo.url} has `rev: {repo.rev}`; "
                "pin it as a full commit SHA with its tag in a comment (`rev: <sha> # v1.2.3`)"
            )
        for hook in repo.hooks:
            if _is_docker_hook(hook):
                parts = hook.keys.get("entry", "").split()
                if not parts or not _PINNED_IMAGE.fullmatch(parts[0]):
                    errors.append(
                        f"{CONFIG}:{hook.line}: docker hook {hook.id} has no `entry` naming its image as name:tag@sha256:<digest>, "
                        "so the hook repository's manifest decides what runs"
                    )
            for dependency, number in hook.dependencies:
                if not (_PYTHON_PIN.fullmatch(dependency) or _NODE_PIN.fullmatch(dependency)):
                    errors.append(f"{CONFIG}:{number}: hook {hook.id} depends on `{dependency}` without an exact version (`name==1.2.3`)")
    return errors


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else REPO_ROOT / CONFIG
    errors = check(path.read_text())
    for error in errors:
        print(f"::error::{error}")
    if errors:
        return 1
    print("Every hook repository, docker hook image and hook dependency is pinned.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
