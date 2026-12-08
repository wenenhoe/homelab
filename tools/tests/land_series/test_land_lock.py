"""The landing lock: one run lands on a base at a time, and a run that is waiting says so once."""

from __future__ import annotations

import os
from contextlib import ExitStack
from pathlib import Path

import pytest
from land_series.lock import LOCKS_DIR, landing_lock


def test_a_free_lock_is_taken_without_a_word(tmp_path: Path) -> None:
    said: list[str] = []

    with landing_lock(tmp_path, "origin/main", said.append, sleep=pytest.fail):
        assert (tmp_path / "land-series" / LOCKS_DIR / "origin-main.lock").exists()

    assert said == []


def test_a_run_waits_for_the_holder_and_says_so_once(tmp_path: Path) -> None:
    said: list[str] = []
    holder = ExitStack()
    holder.enter_context(landing_lock(tmp_path, "origin/main", said.append))
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 3:
            holder.close()

    with landing_lock(tmp_path, "origin/main", said.append, sleep=nap):
        assert len(naps) == 3

    assert said == ["another run is landing on origin/main; waiting for it to finish", "the other run has finished landing on origin/main"]


def test_another_base_is_not_held_up(tmp_path: Path) -> None:
    said: list[str] = []

    with landing_lock(tmp_path, "origin/main", said.append), landing_lock(tmp_path, "origin/develop", said.append, sleep=pytest.fail):
        assert (tmp_path / "land-series" / LOCKS_DIR / "origin-develop.lock").exists()

    assert said == []


def test_the_lock_is_let_go_when_the_block_fails(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError), landing_lock(tmp_path, "origin/main", print):
        raise RuntimeError("landing failed")

    said: list[str] = []
    with landing_lock(tmp_path, "origin/main", said.append, sleep=pytest.fail):
        assert said == []


def test_the_lock_file_is_private_to_the_user(tmp_path: Path) -> None:
    with landing_lock(tmp_path, "origin/main", print):
        pass

    assert os.stat(tmp_path / "land-series" / LOCKS_DIR / "origin-main.lock").st_mode & 0o077 == 0
