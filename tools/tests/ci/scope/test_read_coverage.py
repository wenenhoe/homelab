"""Tests for ci.scope.read_coverage: which files the unit tests open that no `python_unit_tests` glob covers."""

from __future__ import annotations

from pathlib import Path

import pytest
from ci.scope import filter_scope, read_coverage

REPO_ROOT = Path(__file__).resolve().parents[4]
GLOBS = ["tools/**", "ansible/**"]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name in ("tools/a.py", "ansible/roles/r/molecule/s/files/f.yaml", "docs/x.md", ".git/config", "tools/__pycache__/a.pyc"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x\n")
    return tmp_path


def opened(root: Path, *names: str) -> list[str]:
    return [str(root / name) for name in names]


def test_a_file_under_a_glob_is_covered(root: Path) -> None:
    assert read_coverage.uncovered(root, opened(root, "tools/a.py", "ansible/roles/r/molecule/s/files/f.yaml"), GLOBS) == []


def test_a_file_outside_every_glob_is_reported_by_its_repo_relative_path(root: Path) -> None:
    assert read_coverage.uncovered(root, opened(root, "docs/x.md", "tools/a.py"), GLOBS) == ["docs/x.md"]


@pytest.mark.parametrize("name", [".git/config", "tools/__pycache__/a.pyc", "docs/missing.md"], ids=["git-metadata", "bytecode", "absent-file"])
def test_what_is_not_repository_content_is_left_out(root: Path, name: str) -> None:
    assert read_coverage.uncovered(root, opened(root, name), GLOBS) == []


def test_a_recorder_notes_a_file_read_under_its_root_by_relative_or_absolute_path(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = read_coverage.Recorder(root)
    monkeypatch.chdir(root)

    (root / "docs/x.md").read_text()
    open("tools/a.py").close()

    assert {"docs/x.md", "tools/a.py"} <= {Path(path).relative_to(root).as_posix() for path in recorder.opened}


def test_a_recorder_ignores_writes_and_files_outside_its_root(root: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    recorder = read_coverage.Recorder(root)
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "f.txt"
    elsewhere.write_text("x\n")

    (root / "written.txt").write_text("x\n")
    elsewhere.read_text()

    assert recorder.opened == set()


def test_the_report_names_each_uncovered_file(root: Path) -> None:
    (root / ".github").mkdir()
    (root / filter_scope.FILTERS_FILE).write_text("python_unit_tests:\n  - 'tools/**'\n")

    lines = read_coverage.report(root, opened(root, "tools/a.py", "docs/x.md"))

    assert lines[-1] == "  docs/x.md"
    assert "1 file(s)" in lines[0]


def test_the_report_is_empty_when_the_filter_covers_every_file(root: Path) -> None:
    (root / ".github").mkdir()
    (root / filter_scope.FILTERS_FILE).write_text("python_unit_tests:\n  - 'tools/**'\n")

    assert read_coverage.report(root, opened(root, "tools/a.py")) == []


@pytest.mark.parametrize(
    "path",
    [
        "ansible/roles/caddy/molecule/served_file/files/docker_no_image/caddy/compose.yaml",
        "ansible/roles/molecule_helpers/tasks/force_remove_tmp_dirs.yaml",
        "ansible/roles/secrets/molecule/rotate_secret/cleanup.yml",
        "docker/caddy/compose.yaml",
        "docs/topics/engineering/ci/change-scoping.md",
        "tofu/variables.tf",
        ".github/renovate.json5",
        ".config/.pre-commit-config.yaml",
    ],
    ids=["scenario-fixture", "helper-task", "scenario-cleanup", "compose", "doc", "tofu", "renovate", "lint-config"],
)
def test_the_real_filter_covers_a_file_a_test_reads(path: str) -> None:
    # The first three are the files of the changes that turned a test red on main without queueing it.
    assert filter_scope.matched(filter_scope.globs_of(REPO_ROOT, "python_unit_tests"), [path]) == [path]
