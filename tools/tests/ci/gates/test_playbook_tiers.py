"""Tests for ci.gates.playbook_tiers: one case per rule, then the real registry.

Run via `uv run pytest tests/ -v` from tools/.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ci.gates import playbook_tiers as tiers

PLAYBOOKS = {"a.yaml", "b.yaml"}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "t").mkdir()
    (tmp_path / "t/test_a.py").write_text("", encoding="utf-8")
    return tmp_path


def rules(entries: object, playbooks: set[str], root: Path) -> list[tuple[str, str]]:
    return [(violation.name, violation.rule) for violation in tiers.check(entries, playbooks, root)]


def test_a_registry_naming_every_playbook_passes(root):
    entries = {"a.yaml": {"tier": "static", "tests": ["t/test_a.py"]}, "b.yaml": {"tier": "roles-only"}}
    assert rules(entries, PLAYBOOKS, root) == []


def test_a_none_with_a_reason_passes(root):
    entries = {"a.yaml": {"tier": "none", "reason": "one-off"}, "b.yaml": {"tier": "roles-only"}}
    assert rules(entries, PLAYBOOKS, root) == []


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        pytest.param({"a.yaml": {"tier": "roles-only"}}, [("b.yaml", "unlisted")], id="unlisted"),
        pytest.param({"a.yaml": {"tier": "roles-only"}, "b.yaml": {"tier": "roles-only"}, "c.yaml": {"tier": "roles-only"}}, [("c.yaml", "stale")], id="stale"),
        pytest.param({"a.yaml": {"tier": "fast"}, "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "tier")], id="unknown-tier"),
        pytest.param({"a.yaml": {}, "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "tier")], id="no-tier"),
        pytest.param({"a.yaml": "static", "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "tier")], id="entry-not-a-mapping"),
        pytest.param({"a.yaml": {"tier": "none"}, "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "reason")], id="none-without-reason"),
        pytest.param({"a.yaml": {"tier": "none", "reason": "  "}, "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "reason")], id="none-with-blank-reason"),
        pytest.param({"a.yaml": {"tier": "gate"}, "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "tests")], id="tier-without-tests"),
        pytest.param({"a.yaml": {"tier": "gate", "tests": []}, "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "tests")], id="tier-with-empty-tests"),
        pytest.param(
            {"a.yaml": {"tier": "static", "tests": ["t/gone.py"]}, "b.yaml": {"tier": "roles-only"}}, [("a.yaml", "test-missing")], id="test-file-missing"
        ),
    ],
)
def test_each_rule_names_the_playbook_it_fails(root, entries, expected):
    assert rules(entries, PLAYBOOKS, root) == expected


def test_a_registry_that_is_not_a_mapping_is_refused(root):
    assert rules(["a.yaml"], PLAYBOOKS, root) == [(tiers.REGISTRY, "shape")]


def test_main_fails_when_there_is_no_playbook(tmp_path, monkeypatch, capsys):
    (tmp_path / tiers.PLAYBOOKS_DIR).mkdir(parents=True)
    (tmp_path / tiers.REGISTRY).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / tiers.REGISTRY).write_text("", encoding="utf-8")
    monkeypatch.setattr(tiers, "REPO_ROOT", tmp_path)
    assert tiers.main() == 1
    assert "nothing was checked" in capsys.readouterr().err


def test_the_real_registry_covers_every_playbook():
    assert tiers.main() == 0
