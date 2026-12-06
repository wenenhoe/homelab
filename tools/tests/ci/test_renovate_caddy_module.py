"""Tests for the Renovate manager that tracks the Caddy image's DNS module.

The module has no release tags, so this manager is the only thing that proposes a newer version of it. If the
Dockerfile's `xcaddy build --with` line or the manager's pattern changes so they no longer match, Renovate stops
opening pull requests for the module with no error, and the image keeps building the version last pinned.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from ci import json5

REPO_ROOT = Path(__file__).resolve().parents[3]
DOCKERFILE = REPO_ROOT / "docker/caddy/Dockerfile"
PSEUDO_VERSION = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+-[0-9]{14}-[0-9a-f]{12}")


@pytest.fixture(scope="module")
def manager() -> dict:
    config = json5.loads((REPO_ROOT / ".github/renovate.json5").read_text())
    (found,) = [m for m in config["customManagers"] if m["managerFilePatterns"] == ["/^docker/caddy/Dockerfile$/"]]
    return found


def groups(manager: dict, text: str) -> list[dict[str, str]]:
    # Renovate writes a named group as `(?<name>`; Python writes it `(?P<name>`.
    patterns = [re.compile(re.sub(r"\(\?<(?=[A-Za-z])", "(?P<", pattern)) for pattern in manager["matchStrings"]]
    return [match.groupdict() for pattern in patterns for match in pattern.finditer(text)]


class TestCaddyModule:
    def test_the_module_is_tracked_as_a_go_module(self, manager):
        assert manager["datasourceTemplate"] == "go"

    def test_the_dockerfile_pins_the_module_by_pseudo_version_and_the_manager_reads_it(self, manager):
        (found,) = groups(manager, DOCKERFILE.read_text())
        assert found["depName"] == "github.com/caddy-dns/digitalocean"
        assert PSEUDO_VERSION.fullmatch(found["currentValue"])

    def test_a_module_with_no_version_is_not_read_as_a_pin(self, manager):
        assert groups(manager, "RUN xcaddy build --with github.com/caddy-dns/digitalocean\n") == []
