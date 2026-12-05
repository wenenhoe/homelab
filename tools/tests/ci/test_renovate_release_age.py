"""Tests for the release-age rules of .github/renovate.json5.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ci import json5

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def config() -> dict:
    return json5.loads((REPO_ROOT / ".github/renovate.json5").read_text())


def rules_for(config: dict, datasource: str) -> list[dict]:
    return [rule for rule in config["packageRules"] if datasource in rule.get("matchDatasources", []) and "minimumReleaseAge" in rule]


class TestReleaseAge:
    def test_a_docker_tag_waits_three_days(self, config):
        assert [rule["minimumReleaseAge"] for rule in rules_for(config, "docker")] == ["3 days"]

    def test_a_go_module_waits_the_same_three_days_in_the_same_rule(self, config):
        assert [(rule["matchDatasources"], rule["minimumReleaseAge"]) for rule in rules_for(config, "go")] == [(["docker", "go"], "3 days")]

    def test_a_tag_from_a_registry_that_gives_no_release_time_is_not_held_as_pending(self, config):
        # Under Renovate's default, `timestamp-required`, such a tag never opens a pull request.
        assert [rule["minimumReleaseAgeBehaviour"] for rule in rules_for(config, "docker")] == ["timestamp-optional"]

    def test_a_fix_for_a_known_vulnerability_is_not_held(self, config):
        assert "minimumReleaseAge" in config["vulnerabilityAlerts"]
        assert config["vulnerabilityAlerts"]["minimumReleaseAge"] is None
