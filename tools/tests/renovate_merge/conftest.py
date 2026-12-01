"""Fixtures for the renovate_merge tests."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from _renovate_github import FakeGitHub


@pytest.fixture
def github(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    """A fake `gh` first on PATH, requiring one check named `build`."""
    bin_dir = tmp_path_factory.mktemp("bin")
    gh = bin_dir / "gh"
    gh.write_text(f'#!/bin/sh\nexec {sys.executable} {Path(__file__).parent / "fake_gh.py"} "$@"\n')
    gh.chmod(0o755)
    state_file = tmp_path_factory.mktemp("gh-state") / "state.json"
    state_file.write_text(json.dumps({"prs": [], "required": ["build"], "logged_out": False, "merge_error": "", "merges": [], "calls": []}))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_STATE", str(state_file))
    return FakeGitHub(state_file)


@pytest.fixture
def no_sleep() -> list[float]:
    """A `sleep` that records the pauses asked for instead of waiting."""
    return []
