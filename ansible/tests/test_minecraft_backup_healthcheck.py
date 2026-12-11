"""The healthcheck of Minecraft's `backups` service, run as written against a directory of tars of chosen ages.

The command is read from `docker/minecraft/compose.yaml.j2`, with Compose's `$$` turned back into `$` and `/backups`
pointed at a temporary directory, and run by `sh` with a `pgrep` that answers as the test says. What it decides is
what Beszel reports for the container, so it is asserted here, not left to a deploy.

Run via `uv run pytest ansible/tests/ -v`.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
COMPOSE = REPO / "docker/minecraft/compose.yaml.j2"
MINUTE = 60


def _command() -> str:
    # The template's only Jinja is inside quoted strings, so it parses as it is.
    healthcheck = yaml.safe_load(COMPOSE.read_text())["services"]["backups"]["healthcheck"]
    assert healthcheck["test"][0] == "CMD-SHELL"
    return healthcheck["test"][1].replace("$$", "$")


def _run(tmp_path: Path, tars: dict[str, int], crond_alive: bool = True) -> int:
    """Run the check over `tars` (name -> minutes old); return its exit code."""
    volume = tmp_path / "backups"
    volume.mkdir()
    for name, minutes in tars.items():
        path = volume / name
        path.write_bytes(b"x")
        stamp = time.time() - minutes * MINUTE
        os.utime(path, (stamp, stamp))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pgrep = bin_dir / "pgrep"
    pgrep.write_text(f"#!/bin/sh\nexit {0 if crond_alive else 1}\n")
    pgrep.chmod(0o755)
    command = _command().replace("/backups", str(volume))
    result = subprocess.run(["sh", "-c", command], env={"PATH": f"{bin_dir}:{os.environ['PATH']}"}, capture_output=True, text=True, check=False)
    return result.returncode


CASES = {
    "an empty volume, as before the first backup": ({}, True, 0),
    "one tar from this morning": ({"world-1.tar.gz": 60}, True, 0),
    "one tar from yesterday's run, a day old": ({"world-1.tar.gz": 24 * 60}, True, 0),
    "one tar past the 26 hours a missed backup leaves": ({"world-1.tar.gz": 27 * 60}, True, 1),
    "the old and the new tar a minute after a backup": ({"world-1.tar.gz": 24 * 60, "world-2.tar.gz": 1}, True, 0),
    "two tars the prune left, the newest 20 minutes old": ({"world-1.tar.gz": 24 * 60 + 20, "world-2.tar.gz": 20}, True, 1),
    "two tars and the newest from a day before": ({"world-1.tar.gz": 48 * 60, "world-2.tar.gz": 24 * 60}, True, 1),
    "a file that is not a tar, beside one": ({"world-1.tar.gz": 60, ".mc-backup-lock": 400 * 60}, True, 0),
    "a healthy volume with crond gone": ({"world-1.tar.gz": 60}, False, 1),
}


@pytest.mark.parametrize(("tars", "crond_alive", "expected"), CASES.values(), ids=CASES.keys())
def test_the_check_reports_what_a_backup_run_left(tmp_path, tars, crond_alive, expected):
    assert (_run(tmp_path, tars, crond_alive) != 0) == bool(expected)
