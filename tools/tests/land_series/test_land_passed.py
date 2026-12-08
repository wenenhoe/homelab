"""Checks that passed on a state are remembered across replays, and only then."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from _series_repo import Author, Repo, series_file
from land_series.manifest import Layer, order_layers, parse_series
from land_series.passed import MAX_AGE_SECONDS, Passed, age, cache_dir
from land_series.replay import Check, ReplayError, TipCheck, replay

# Appends a line to the log per run, and fails when a.txt says so.
CHECK = (
    "import os, pathlib\n"
    "open(os.environ['LAND_LOG'], 'a').write('ran' + chr(10))\n"
    "raise SystemExit(1 if pathlib.Path('a.txt').read_text().strip() == 'bad' else 0)\n"
)
UNAVAILABLE_CHECK = "import os\nopen(os.environ['LAND_LOG'], 'a').write('ran' + chr(10))\nraise SystemExit(75)\n"


def check(script: str = CHECK) -> Check:
    return Check((sys.executable, "-c", script))


def layers_of(*patches: tuple[str, bytes]) -> list[Layer]:
    return order_layers(parse_series(series_file([(f"{layer_id} slug-{layer_id[:4]}", patch) for layer_id, patch in patches])))


def run_replay(repo: Repo, layers: list[Layer], passed: Passed | None, *, checks: list[Check] | None = None, tips: list[TipCheck] | None = None) -> list[str]:
    said: list[str] = []
    replay(repo.path, layers, checks or [], lambda stops: True, base="main", progress=said.append, tip_checks=tips or [], passed=passed)
    return said


@pytest.fixture
def log(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path_factory.mktemp("log") / "checks.log"
    monkeypatch.setenv("LAND_LOG", str(path))
    return path


@pytest.fixture
def passed(tmp_path_factory: pytest.TempPathFactory) -> Passed:
    return Passed(tmp_path_factory.mktemp("passed"))


def runs(log: Path) -> int:
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_a_pass_is_seen_again_under_its_key_and_not_under_another(tmp_path: Path) -> None:
    store = Passed(tmp_path, clock=lambda: 1000.0)
    key = store.key(["a", "b"])

    store.record(key)

    assert (store.seen(key), store.seen(store.key(["ab"])), store.seen(store.key(["a", "c"]))) == ("0s ago", None, None)


def test_a_pass_older_than_a_week_is_not_believed(tmp_path: Path) -> None:
    now = [1000.0]
    store = Passed(tmp_path, clock=lambda: now[0])
    key = store.key(["a"])
    store.record(key)

    now[0] += MAX_AGE_SECONDS
    still = store.seen(key)
    now[0] += 1

    assert (still, store.seen(key)) == ("7d ago", None)


def test_recording_a_pass_deletes_those_older_than_a_week_and_keeps_the_rest(tmp_path: Path) -> None:
    now = 10_000_000.0
    old, recent, other = Passed.key(["old"]), Passed.key(["recent"]), Passed.key(["other"])
    for key, written in ((old, now - MAX_AGE_SECONDS - 60), (recent, now - MAX_AGE_SECONDS + 60)):
        (tmp_path / key).write_text("0")
        os.utime(tmp_path / key, (written, written))
    (tmp_path / "a-directory").mkdir()

    Passed(tmp_path, clock=lambda: now).record(other)

    assert sorted(path.name for path in tmp_path.iterdir()) == sorted([recent, other, "a-directory"])


def test_a_fresh_run_believes_nothing_but_still_records(tmp_path: Path) -> None:
    key = Passed.key(["a"])
    Passed(tmp_path, reuse=False).record(key)

    assert (Passed(tmp_path, reuse=False).seen(key), Passed(tmp_path).seen(key)) == (None, "0s ago")


def test_a_cache_that_cannot_be_written_is_not_an_error(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("not a directory")
    store = Passed(blocked / "inside")

    store.record(store.key(["a"]))

    assert store.seen(store.key(["a"])) is None


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(5, "5s ago"), (120, "2m ago"), (2 * 3600, "2h ago"), (3 * 86400, "3d ago")],
    ids=["seconds", "minutes", "hours", "days"],
)
def test_an_age_reads_in_the_largest_unit_that_fits(seconds: float, text: str) -> None:
    assert age(seconds) == text


def test_the_cache_is_under_the_users_cache_directory_outside_any_clone() -> None:
    assert cache_dir({"XDG_CACHE_HOME": "/x"}) == Path("/x/homelab/land-series/passed")
    assert cache_dir({"HOME": "/home/u"}) == Path("/home/u/.cache/homelab/land-series/passed")


def test_a_second_replay_of_the_same_series_does_not_run_the_check_again(repo: Repo, author: Author, log: Path, passed: Passed) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))
    run_replay(repo, layers, passed, checks=[check()])

    said = run_replay(repo, layers, passed, checks=[check()])

    assert runs(log) == 1
    assert any("remembered, it passed on this state" in line for line in said)
    assert not any("running" in line for line in said)


def test_a_replay_that_failed_later_leaves_the_earlier_layers_remembered(repo: Repo, author: Author, log: Path, passed: Passed) -> None:
    good = author.patch("docs: write a", {"a.txt": "one\n"})
    bad = author.patch("docs: write b", {"a.txt": "bad\n"})
    with pytest.raises(ReplayError, match="fails"):
        run_replay(repo, layers_of(("0001a", good), ("0002a", bad)), passed, checks=[check()])
    assert runs(log) == 2

    with pytest.raises(ReplayError, match="fails"):
        run_replay(repo, layers_of(("0001a", good), ("0002a", bad)), passed, checks=[check()])

    assert runs(log) == 3  # the first layer was remembered; the failed one ran again


def test_a_changed_tree_runs_the_check_again(repo: Repo, author: Author, log: Path, passed: Passed) -> None:
    first = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))
    run_replay(repo, first, passed, checks=[check()])
    other = Author(repo, author.path.parent / "other")
    second = layers_of(("0001a", other.patch("docs: write a", {"a.txt": "two\n"})))

    run_replay(repo, second, passed, checks=[check()])

    assert runs(log) == 2


def test_the_hooks_skipped_are_part_of_what_passed(repo: Repo, author: Author, log: Path, passed: Passed, monkeypatch: pytest.MonkeyPatch) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))
    monkeypatch.setenv("SKIP", "zizmor")
    run_replay(repo, layers, passed, checks=[check()])

    monkeypatch.setenv("SKIP", "zizmor,gitleaks")
    run_replay(repo, layers, passed, checks=[check()])

    assert runs(log) == 2


def test_a_fresh_run_runs_the_check_again(repo: Repo, author: Author, log: Path, tmp_path: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))
    run_replay(repo, layers, Passed(tmp_path), checks=[check()])

    run_replay(repo, layers, Passed(tmp_path, reuse=False), checks=[check()])

    assert runs(log) == 2


def test_no_cache_runs_every_time(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))

    run_replay(repo, layers, None, checks=[check()])
    run_replay(repo, layers, None, checks=[check()])

    assert runs(log) == 2


def test_a_tip_check_is_remembered_unless_it_asks_not_to_be(repo: Repo, author: Author, log: Path, passed: Passed) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))
    kept = TipCheck(None, check(), "kept")
    always = TipCheck(None, check(), "always", remember=False)

    run_replay(repo, layers, passed, tips=[kept, always])
    run_replay(repo, layers, passed, tips=[kept, always])

    assert runs(log) == 3  # `kept` once, `always` twice


def test_a_job_that_could_not_run_is_not_remembered_as_a_pass(repo: Repo, author: Author, log: Path, passed: Passed) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))
    tip = TipCheck(None, check(UNAVAILABLE_CHECK), "doc-site")

    run_replay(repo, layers, passed, tips=[tip])
    said = run_replay(repo, layers, passed, tips=[tip])

    assert runs(log) == 2
    assert any("not run: doc-site" in line for line in said)


def test_the_same_final_tree_reached_by_other_commits_is_not_the_same_state(repo: Repo, author: Author, log: Path, passed: Passed) -> None:
    """A tip check reads every commit of the pull request, so a secret added and then replaced must not borrow a pass from a series that never added it."""
    straight = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "two\n"})))
    tip = TipCheck(None, check(), "secret-scan")
    run_replay(repo, straight, passed, tips=[tip])
    other = Author(repo, author.path.parent / "other")
    detour = layers_of(
        ("0001a", other.patch("docs: write a", {"a.txt": "one\n"})),
        ("0001b", other.patch("docs: write b", {"a.txt": "two\n"})),
    )

    run_replay(repo, detour, passed, tips=[tip])

    assert runs(log) == 2
