"""The list of pins that no job runs is the one the pull request jobs' own scope functions give, not one written from memory."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ci.scope import compose_apps, molecule_scope
from renovate_merge.decide import UNEXERCISED_LIST, read_list

ROOT = Path(__file__).resolve().parents[3]
PIN_RE = re.compile(r"@sha256:[0-9a-f]{64}")
# Files whose pin is run by a job that is not scoped by path: the hooks of pre-commit-checks run the hook images, renovate-config-check the Renovate image,
# and mermaid-check the mermaid-cli image.
RUN_BY_OTHER_JOBS = frozenset({".config/.pre-commit-config.yaml", ".github/workflows/renovate.yml", "tools/doc_scripts/check_mermaid.py"})


# The trees whose change queues the unit tests, so a file read here is one a change to which runs this test; a root file is not read.
SCANNED = ("ansible/", "docker/", "tofu/", "tools/", ".github/", ".config/")


def tracked() -> list[str]:
    return subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.splitlines()


def pin_files() -> list[str]:
    """The files that hold a digest, outside the docs, the lockfiles, the tests, the symlinks and the Molecule scenarios (a scenario is its role's own run)."""
    found = []
    for path in tracked():
        if (
            not path.startswith(SCANNED)
            or path.startswith("docs/")
            or path.endswith(".lock")
            or "/tests/" in f"/{path}"
            or "/molecule/" in path
            or (ROOT / path).is_symlink()
            or not (ROOT / path).is_file()
        ):
            continue
        try:
            text = (ROOT / path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if PIN_RE.search(text):
            found.append(path)
    return found


def exercised(files: list[str]) -> set[str]:
    """The files a job that runs an image is queued for, by the functions pr-checks.yml's detect-changes calls."""
    _, log = molecule_scope.roles_to_test(ROOT, files)
    assert not any("every role" in line for line in log), "a file queued every role, which hides the others"
    run = {path for path in files if any(line.startswith(f"{path}: ") and "->" not in line for line in log)}
    for path in files:
        if compose_apps.changed_apps(ROOT, [path]) or compose_apps.changed_dockerfiles(ROOT, [path]) or compose_apps.excluded_compose_files(ROOT, [path]):
            run.add(path)
    return run | (RUN_BY_OTHER_JOBS & set(files))


def test_the_list_is_the_pins_no_job_runs() -> None:
    files = pin_files()

    assert sorted(set(files) - exercised(files)) == sorted(read_list(ROOT / UNEXERCISED_LIST))


def test_every_file_on_the_list_still_holds_a_pin() -> None:
    assert sorted(set(read_list(ROOT / UNEXERCISED_LIST)) - set(pin_files())) == []


def test_the_files_that_other_jobs_run_hold_a_pin_and_exist() -> None:
    assert sorted(RUN_BY_OTHER_JOBS - set(pin_files())) == []
