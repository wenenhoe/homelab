"""A run that goes on without a terminal: what it records, what an attached terminal draws from that, and how it is started, found and stopped."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from _series_github import FakeGitHub
from _series_repo import Author, Repo, git, series_file
from land_series import __main__ as cli
from land_series.manifest import order_layers, parse_series
from land_series.review import Change, Stop
from land_series.runs import (
    ABORTED,
    ANSWERS,
    CHILD_LOG,
    EVENTS,
    KEEP_RUNS,
    META,
    EventLog,
    Recorder,
    RunError,
    abort,
    attach,
    claimed_by,
    describe,
    find,
    inspect,
    list_runs,
    prune,
    runs_dir,
    start,
)

TOOLS = Path(__file__).resolve().parents[2]
PASS = f"{sys.executable} -c pass"


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "20261208-010203-abcd"
    (directory / ANSWERS).mkdir(parents=True)
    return directory


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def sleeper(directory: Path, pid_file: str = "") -> subprocess.Popen[bytes]:
    """A process in a session of its own whose command line names `directory`, as a detached run's does."""
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", str(directory)], start_new_session=True)
    (directory / META).write_text(json.dumps({"pid": process.pid, "argv": [], "started": time.time(), "cwd": "."}))
    return process


@pytest.fixture
def sleeping(run_dir: Path):
    process = sleeper(run_dir)
    yield process
    process.kill()
    process.wait()


def pipe() -> tuple[io.StringIO, io.StringIO]:
    return io.StringIO(), io.StringIO()


def test_an_event_log_reads_only_what_is_new_and_waits_for_a_line_that_is_not_finished(run_dir: Path) -> None:
    log = EventLog(run_dir, clock=lambda: 5.0)
    log.append("say", m="one")
    first, offset = log.read()
    log.append("say", m="two")
    with log.path.open("a") as handle:
        handle.write('{"t": "say", "ts": 6.0, "m": "thr')  # the run is mid-write
    second, later = log.read(offset)
    with log.path.open("a") as handle:
        handle.write('ee"}\n')
    third, _ = log.read(later)

    assert ([event["m"] for event in first], [event["m"] for event in second], [event["m"] for event in third]) == (["one"], ["two"], ["three"])


def test_a_burst_of_live_blocks_is_recorded_as_its_first_and_an_erase_always_is(run_dir: Path) -> None:
    clock = Clock()
    recorder = Recorder(run_dir, clock=clock)

    recorder.display(["a"])
    clock.now += 0.01
    recorder.display(["b"])
    clock.now += 0.01
    recorder.display([])
    clock.now += 1
    recorder.display(["c"])

    assert [event["lines"] for event in EventLog(run_dir).read()[0]] == [["a"], [], ["c"]]


def test_an_attached_terminal_draws_what_the_run_said_with_the_time_each_check_took(run_dir: Path) -> None:
    wall = Clock()
    recorder = Recorder(run_dir, wall=wall)
    recorder.say("commit 0001a: applying the patch on origin/main")
    wall.now = 1.0
    recorder.say("commit 0001a: running `uv run pytest x`")
    wall.now = 4.5
    recorder.say_done("checked 1 commits in 4.5s")
    recorder.table([("0001a", "replayed", "docs: write one")])
    recorder.out("Review the branches")
    recorder.end(0)
    stream, stdout = pipe()

    status = attach(run_dir, stream, stdout)

    assert status == 0
    assert stream.getvalue().splitlines() == [
        "",
        "commit 0001a",
        "  • applying the patch on origin/main",
        "  ✓ pytest x  3.5s",
        "",
        "checked 1 commits in 4.5s",
    ]
    assert stdout.getvalue().splitlines() == ["0001a  replayed  docs: write one", "Review the branches"]


@pytest.mark.parametrize(
    ("status", "aborted", "remove", "kept"),
    [
        pytest.param(0, False, True, False, id="a clean finish is deleted once drawn"),
        pytest.param(0, False, False, True, id="--keep keeps it"),
        pytest.param(1, False, True, True, id="a failure stays to be read"),
        pytest.param(ABORTED, True, True, True, id="an abort stays"),
    ],
)
def test_a_run_is_deleted_once_drawn_to_a_clean_end_and_otherwise_kept(run_dir: Path, status: int, aborted: bool, remove: bool, kept: bool) -> None:
    recorder = Recorder(run_dir)
    recorder.say("commit 0001a: running `x`")
    recorder.log.append("end", status=status, aborted=aborted)
    stream, stdout = pipe()

    assert attach(run_dir, stream, stdout, remove=remove) == status

    assert run_dir.exists() is kept


def test_a_second_terminal_whose_run_was_deleted_under_it_says_so_and_ends_clean(run_dir: Path, sleeping: subprocess.Popen[bytes]) -> None:
    Recorder(run_dir).say("commit 0001a: running `x`")
    stream, stdout = pipe()

    def other_terminal_finishes(_: float) -> None:
        shutil.rmtree(run_dir)

    assert attach(run_dir, stream, stdout, sleep=other_terminal_finishes) == 0
    assert stream.getvalue().splitlines()[-1] == "run 20261208-010203-abcd finished and was cleaned up"


def test_a_failure_marks_the_check_that_was_running_and_ends_with_the_runs_status(run_dir: Path) -> None:
    recorder = Recorder(run_dir)
    recorder.say("commit 0001a: running `uv run pytest x`")
    recorder.fail()
    recorder.err("land_series: commit 0001a fails `uv run pytest x`")
    recorder.end(1)
    stream, stdout = pipe()

    assert attach(run_dir, stream, stdout) == 1
    assert "  ✗ pytest x" in stream.getvalue()
    assert stream.getvalue().splitlines()[-1] == "land_series: commit 0001a fails `uv run pytest x`"


def test_a_question_is_put_to_the_terminal_and_its_answer_is_written_where_the_run_reads_it(run_dir: Path) -> None:
    recorder = Recorder(run_dir)
    recorder.log.append("ask", n=1, kind="merge", text=["Pull request 0001 (docs: one): its checks passed.", "  https://example.test/pull/1"])
    recorder.end(0)
    prompts: list[str] = []
    stream, stdout = pipe()

    attach(run_dir, stream, stdout, answer=lambda prompt: prompts.append(prompt) or "yes", remove=False)

    assert prompts == ["Review it, then type 'yes' to merge: "]
    assert stdout.getvalue().splitlines() == ["Pull request 0001 (docs: one): its checks passed.", "  https://example.test/pull/1"]
    assert (run_dir / ANSWERS / "1").read_text() == "yes"
    assert [event["n"] for event in EventLog(run_dir).read()[0] if event["t"] == "answer"] == [1]


def test_a_run_that_asks_gets_whatever_is_not_yes_as_no(run_dir: Path) -> None:
    waits = []

    def sleep(_: float) -> None:
        waits.append(1)
        (run_dir / ANSWERS / "1").write_text("no")

    recorder = Recorder(run_dir, sleep=sleep)
    pull = type("PullStub", (), {"number": "0001", "title": "docs: one", "layers": [object()]})()

    assert recorder.ask_merge(pull, "https://example.test/pull/1", ["Worth asking for a review:"]) is False
    assert waits == [1]
    (ask,) = [event for event in EventLog(run_dir).read()[0] if event["t"] == "ask"]
    assert (ask["kind"], ask["text"]) == (
        "merge",
        ["Pull request 0001 (docs: one): its checks passed.", "  https://example.test/pull/1", "Worth asking for a review:"],
    )


def test_the_stop_list_is_asked_with_its_summary_and_diff_and_yes_replays(run_dir: Path, repo: Repo, author: Author) -> None:
    recorder = Recorder(run_dir, sleep=lambda _: (run_dir / ANSWERS / "1").write_text("yes"))
    (layer,) = order_layers(parse_series(series_file([("0001a one", author.patch("docs: one", {"a.txt": "one\n"}))])))
    stops = [Stop(layer, (Change("tools/x.py", 1, 0),), "diff --git a/tools/x.py b/tools/x.py\n+x\n")]

    assert recorder.ask_stops(stops) is True

    (ask,) = [event for event in EventLog(run_dir).read()[0] if event["t"] == "ask"]
    assert ask["kind"] == "stops"
    assert "diff --git a/tools/x.py" in ask["diff"]
    assert any("0001a" in line and "docs: one" in line for line in ask["summary"])


def test_viewing_the_diff_pages_it_and_asks_again(run_dir: Path) -> None:
    recorder = Recorder(run_dir)
    recorder.log.append("ask", n=1, kind="stops", summary=["tools code", "    +1 -0  tools/x.py"], diff="the diff\n")
    recorder.end(0)
    replies = iter(["v", "yes"])
    paged: list[str] = []
    stream, stdout = pipe()

    attach(run_dir, stream, stdout, answer=lambda prompt: next(replies), page=paged.append, remove=False)

    assert paged == ["the diff\n"]
    assert (run_dir / ANSWERS / "1").read_text() == "yes"
    assert stdout.getvalue().splitlines()[:2] == ["tools code", "    +1 -0  tools/x.py"]


def test_with_no_keyboard_a_question_stays_asked(run_dir: Path) -> None:
    recorder = Recorder(run_dir)
    recorder.log.append("ask", n=1, kind="merge", text=["a question"])
    recorder.end(0)
    stream, stdout = pipe()

    attach(run_dir, stream, stdout, answer=None, remove=False)

    assert not (run_dir / ANSWERS / "1").exists()


def test_a_question_already_answered_is_not_asked_again_by_a_second_terminal(run_dir: Path) -> None:
    recorder = Recorder(run_dir)
    recorder.log.append("ask", n=1, kind="merge", text=["a question"])
    recorder.log.append("answer", n=1)
    recorder.end(0)
    asked: list[str] = []
    stream, stdout = pipe()

    attach(run_dir, stream, stdout, answer=lambda prompt: asked.append(prompt) or "yes", remove=False)

    assert asked == []


def test_a_run_whose_process_is_gone_without_an_end_is_reported_dead(run_dir: Path) -> None:
    dead = subprocess.Popen([sys.executable, "-c", "pass", str(run_dir)])
    dead.wait()
    (run_dir / META).write_text(json.dumps({"pid": dead.pid, "argv": [], "started": 0, "cwd": "."}))
    Recorder(run_dir).say("commit 0001a: running `x`")
    stream, stdout = pipe()

    status = attach(run_dir, stream, stdout, sleep=lambda _: None)

    assert status == 1
    assert f"the run stopped without finishing; see {run_dir / CHILD_LOG}" in stream.getvalue()


def test_ctrl_c_on_an_attach_leaves_the_run_going(run_dir: Path, sleeping: subprocess.Popen[bytes]) -> None:
    Recorder(run_dir).say("commit 0001a: running `x`")
    stream, stdout = pipe()

    def interrupt(_: float) -> None:
        raise KeyboardInterrupt

    assert attach(run_dir, stream, stdout, sleep=interrupt) == 130
    assert "detached; run 20261208-010203-abcd goes on" in stream.getvalue()
    assert sleeping.poll() is None


@pytest.mark.parametrize(
    ("events", "state", "status", "asking"),
    [
        pytest.param([("say", {"m": "commit 0001a: applying"})], "running", None, "", id="going"),
        pytest.param([("ask", {"n": 1, "kind": "merge", "text": []})], "waiting", None, "a merge", id="waiting for a merge"),
        pytest.param([("ask", {"n": 1, "kind": "stops", "summary": [], "diff": ""})], "waiting", None, "the stop list", id="waiting for the stop list"),
        pytest.param([("ask", {"n": 1, "kind": "merge", "text": []}), ("answer", {"n": 1})], "running", None, "", id="answered"),
        pytest.param([("end", {"status": 0})], "finished", 0, "", id="finished"),
        pytest.param([("end", {"status": ABORTED, "aborted": True})], "aborted", ABORTED, "", id="aborted"),
    ],
)
def test_a_runs_state_is_read_from_its_log_and_its_process(
    run_dir: Path, sleeping: subprocess.Popen[bytes], events: list[tuple[str, dict]], state: str, status: int | None, asking: str
) -> None:
    for kind, fields in events:
        EventLog(run_dir).append(kind, **fields)

    info = inspect(run_dir)

    assert (info.state, info.status, info.asking) == (state, status, asking)


def test_a_runs_long_command_line_is_found_whatever_width_ps_would_cut_it_to(
    run_dir: Path, sleeping: subprocess.Popen[bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COLUMNS", "40")

    assert inspect(run_dir).state == "running"


def test_a_process_that_is_not_the_run_is_not_taken_for_it(run_dir: Path) -> None:
    (run_dir / META).write_text(json.dumps({"pid": os.getpid(), "argv": [], "started": 0, "cwd": "."}))  # alive, but its command line does not name the run

    assert inspect(run_dir).state == "died"


def test_runs_are_listed_newest_first_and_found_by_the_start_of_their_id(tmp_path: Path) -> None:
    for name in ("20261207-100000-aaaa", "20261208-100000-bbbb"):
        (runs_dir(tmp_path) / name).mkdir(parents=True)

    assert [run.id for run in list_runs(tmp_path)] == ["20261208-100000-bbbb", "20261207-100000-aaaa"]
    assert find(tmp_path, None).id == "20261208-100000-bbbb"
    assert find(tmp_path, "20261207").id == "20261207-100000-aaaa"
    with pytest.raises(RunError, match="names more than one run"):
        find(tmp_path, "2026120")
    with pytest.raises(RunError, match="names no run"):
        find(tmp_path, "nothing")


def test_a_clone_with_no_runs_says_so(tmp_path: Path) -> None:
    with pytest.raises(RunError, match="no detached run"):
        find(tmp_path, None)


def test_the_description_names_the_step_and_what_the_run_waits_for(run_dir: Path, sleeping: subprocess.Popen[bytes]) -> None:
    Recorder(run_dir).say("pull request 0001: waiting for the required checks")
    EventLog(run_dir).append("ask", n=1, kind="merge", text=[])
    (run_dir / META).write_text(json.dumps({"pid": sleeping.pid, "argv": [], "started": 1000.0, "cwd": "."}))

    assert describe([inspect(run_dir)], now=1090.0) == [
        "20261208-010203-abcd  waiting, waiting for you: a merge  started 1m30s ago",
        "  at: pull request 0001: waiting for the required checks",
    ]


def test_abort_stops_the_whole_session_and_the_log_says_so(run_dir: Path, sleeping: subprocess.Popen[bytes]) -> None:
    said = abort(inspect(run_dir))

    sleeping.wait(timeout=10)
    assert said.startswith("run 20261208-010203-abcd was stopped")
    assert sleeping.returncode == -15
    assert inspect(run_dir).state == "aborted"


def test_a_run_that_is_over_cannot_be_aborted(run_dir: Path) -> None:
    Recorder(run_dir).end(0)

    with pytest.raises(RunError, match="is not going"):
        abort(inspect(run_dir))


def test_runs_go_side_by_side_and_each_is_listed_with_its_series_and_step(tmp_path: Path) -> None:
    processes = []
    try:
        for name, series, step in (("20261208-010203-abcd", "first-slug", "replaying one"), ("20261208-010204-abcd", "second-slug", "replaying two")):
            directory = runs_dir(tmp_path) / name
            directory.mkdir(parents=True)
            processes.append(sleeper(directory))
            recorder = Recorder(directory)
            recorder.claim(series, [series])
            recorder.say(step)
        started = start(tmp_path, ["a.series"], tmp_path, spawn=lambda *args, **kwargs: subprocess.Popen([sys.executable, "-c", "pass"]))

        assert started not in {"20261208-010203-abcd", "20261208-010204-abcd"}
        lines = describe([run for run in list_runs(tmp_path) if run.state == "running"], now=time.time() + 5)
        assert [line.split("  ")[:2] for line in lines if not line.startswith("  at:")] == [
            ["20261208-010204-abcd", "second-slug"],
            ["20261208-010203-abcd", "first-slug"],
        ]
        assert [line for line in lines if line.startswith("  at:")] == ["  at: replaying two", "  at: replaying one"]
    finally:
        for process in processes:
            process.kill()
            process.wait()


def test_a_run_names_the_branches_it_holds_and_another_run_sees_them_taken(tmp_path: Path) -> None:
    mine, theirs = runs_dir(tmp_path) / "20261208-010203-abcd", runs_dir(tmp_path) / "20261208-010204-abcd"
    for directory in (mine, theirs):
        directory.mkdir(parents=True)
    processes = [sleeper(mine), sleeper(theirs)]
    try:
        Recorder(mine).claim("first-slug", ["first-slug", "shared"])
        Recorder(theirs).claim("other-slug", ["other-slug", "shared"])

        held = claimed_by(tmp_path, mine, ["shared", "first-slug", "unrelated"])

        assert [(slug, run.id, run.series) for slug, run in held] == [("shared", "20261208-010204-abcd", "other-slug")]
        assert claimed_by(tmp_path, None, ["unrelated"]) == []
    finally:
        for process in processes:
            process.kill()
            process.wait()


def test_a_run_that_is_over_holds_no_branch(tmp_path: Path) -> None:
    directory = runs_dir(tmp_path) / "20261208-010203-abcd"
    directory.mkdir(parents=True)
    process = sleeper(directory)
    try:
        Recorder(directory).claim("first-slug", ["first-slug"])
        assert [slug for slug, _ in claimed_by(tmp_path, None, ["first-slug"])] == ["first-slug"]

        Recorder(directory).end(0)

        assert claimed_by(tmp_path, None, ["first-slug"]) == []
    finally:
        process.kill()
        process.wait()


def test_with_several_runs_going_one_must_be_named_and_with_one_going_it_is_the_default(tmp_path: Path) -> None:
    first, second = runs_dir(tmp_path) / "20261208-010203-abcd", runs_dir(tmp_path) / "20261208-010204-abcd"
    for directory in (first, second):
        directory.mkdir(parents=True)
    one = sleeper(first)
    try:
        Recorder(second).end(0)
        assert find(tmp_path, None).id == "20261208-010203-abcd"
        two = sleeper(second)
        (second / EVENTS).unlink()
        try:
            with pytest.raises(RunError, match="more than one run is going; name one of: 20261208-010204-abcd, 20261208-010203-abcd"):
                find(tmp_path, None)
            assert find(tmp_path, "20261208-010203").id == "20261208-010203-abcd"
        finally:
            two.kill()
            two.wait()
    finally:
        one.kill()
        one.wait()


def test_a_run_is_started_in_a_session_of_its_own_without_the_detach_flag_and_with_its_directory(tmp_path: Path) -> None:
    seen: dict[str, object] = {}

    class Child:
        pid = 4242

    def spawn(command, **kwargs):
        seen.update(command=command, **kwargs)
        return Child()

    run_id = start(tmp_path, ["a.series", "--land"], tmp_path, spawn=spawn)

    directory = runs_dir(tmp_path) / run_id
    assert seen["command"] == [sys.executable, "-m", "land_series", "a.series", "--land", "--run-dir", str(directory)]
    assert (seen["start_new_session"], seen["stdin"], seen["cwd"]) == (True, subprocess.DEVNULL, tmp_path)
    assert json.loads((directory / META).read_text())["pid"] == 4242
    assert oct(directory.stat().st_mode & 0o777) == "0o700"


def test_only_the_newest_runs_are_kept_and_one_that_is_going_never_goes(tmp_path: Path) -> None:
    for number in range(14):
        (runs_dir(tmp_path) / f"20261201-0000{number:02d}-aaaa").mkdir(parents=True)

    prune(tmp_path)

    assert len(list_runs(tmp_path)) == KEEP_RUNS


def foreground(series: Path, repo: Repo, *flags: str) -> int:
    return cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--check", PASS, *flags])


def digits_hidden(text: str) -> str:
    """The times a run took differ between two runs of the same series, and nothing else should."""
    return re.sub(r"\d+(\.\d+)?(m\d\d)?s\b", "N", text)


def test_a_run_drawn_by_an_attach_reads_as_the_same_run_in_the_foreground(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = tmp_path / "one.series"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    assert foreground(series, repo, "--dry-run") == 0
    live = capsys.readouterr()
    directory = tmp_path / "run"
    (directory / ANSWERS).mkdir(parents=True)

    assert foreground(series, repo, "--dry-run", "--run-dir", str(directory)) == 0
    assert capsys.readouterr() == ("", "")  # a recorded run writes to no terminal
    stream, stdout = pipe()
    assert attach(directory, stream, stdout) == 0

    assert digits_hidden(stream.getvalue()) == digits_hidden(live.err)
    assert stdout.getvalue() == live.out


def test_a_series_whose_branch_a_run_still_going_holds_is_refused_before_anything_runs(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = tmp_path / "one.series"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    common = Path(git(repo.path, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    holder = runs_dir(common) / "20261208-010203-abcd"
    (holder / ANSWERS).mkdir(parents=True)
    process = sleeper(holder)
    Recorder(holder).claim("write-one", ["write-one"])
    try:
        assert foreground(series, repo, "--dry-run") == 1
    finally:
        process.kill()
        process.wait()

    assert "series/write-one (run 20261208-010203-abcd, series write-one) is held by a run that is still going" in capsys.readouterr().err
    assert foreground(series, repo, "--dry-run") == 0


def test_an_error_before_the_run_can_say_anything_is_recorded_and_ends_the_run(github: FakeGitHub, repo: Repo, tmp_path: Path) -> None:
    directory = tmp_path / "run"
    (directory / ANSWERS).mkdir(parents=True)

    status = cli.main([str(tmp_path / "missing.series"), "--repo", str(repo.path), "--no-fetch", "--run-dir", str(directory)])

    events = EventLog(directory).read()[0]
    assert status == 1
    assert [event["t"] for event in events] == ["fail", "err", "end"]
    assert "missing.series" in events[1]["m"]


def test_a_crash_is_recorded_with_its_traceback_before_it_goes_on(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    directory = tmp_path / "run"
    (directory / ANSWERS).mkdir(parents=True)

    def crash(*_: object) -> int:
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "execute", crash)

    with pytest.raises(RuntimeError, match="boom"):
        cli.main([str(tmp_path / "x.series"), "--repo", str(repo.path), "--run-dir", str(directory)])

    events = EventLog(directory).read()[0]
    assert [event["t"] for event in events] == ["err", "fail", "end"]
    assert "RuntimeError: boom" in events[0]["m"]
    assert events[-1]["status"] == 1


def wait_until(condition: Callable[[], bool], seconds: float = 90.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the detached run did not finish"
        time.sleep(0.2)


def test_a_detached_run_replays_the_series_on_its_own_and_an_attach_draws_it(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    series = tmp_path / "one.series"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    monkeypatch.chdir(repo.path)
    monkeypatch.setenv("PYTHONPATH", str(TOOLS))

    assert foreground(series, repo, "--detach", "--dry-run") == 0

    started = capsys.readouterr().out
    assert started.startswith("started run ") and "--attach" in started
    common = Path(git(repo.path, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    (run,) = list_runs(common)
    wait_until(lambda: inspect(run.directory).state == "finished")
    assert cli.main(["--repo", str(repo.path), "--status"]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith(f"{run.id}  write-one  finished (exit 0)")
    assert cli.main(["--repo", str(repo.path), "--attach", "--keep"]) == 0
    drawn = capsys.readouterr()
    assert "0001a  replayed  docs: write one" in drawn.out
    assert "commit 0001a" in drawn.err
    assert run.directory.exists()
    assert cli.main(["--repo", str(repo.path), "--attach"]) == 0
    assert not run.directory.exists()


def test_a_run_that_asks_for_a_merge_waits_until_a_terminal_answers_and_then_merges(
    github: FakeGitHub,
    repo: Repo,
    author: Author,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    request: pytest.FixtureRequest,
) -> None:
    """The run is a thread here, since a child process cannot be given the test's stand-in for the pre-push hooks; what it records and waits for is the same."""
    series = tmp_path / "one.series"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    assert foreground(series, repo) == 0
    monkeypatch.setattr(cli, "default_push_checks", list)
    directory = tmp_path / "run"
    (directory / ANSWERS).mkdir(parents=True)
    holder = sleeper(directory)  # what makes the run look alive to an attach that finds no new event
    request.addfinalizer(holder.kill)
    capsys.readouterr()
    result: list[int] = []
    thread = threading.Thread(target=lambda: result.append(foreground(series, repo, "--land", "--run-dir", str(directory))))
    thread.start()

    wait_until(lambda: any(event["t"] == "ask" for event in EventLog(directory).read()[0]))
    assert github.merges_on_main() == []
    assert thread.is_alive()
    stream, stdout = pipe()
    assert attach(directory, stream, stdout, answer=lambda prompt: "yes") == 0
    thread.join(timeout=30)

    assert result == [0]
    assert github.merges_on_main() == ["Merge pull request #1"]
    assert "0001  merged  https://example.test/pull/1" in stdout.getvalue()
    assert "its checks passed" in stdout.getvalue()


def test_status_and_abort_with_nothing_running_say_so(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--repo", str(repo.path), "--status"]) == 0
    assert capsys.readouterr().out.strip() == "this clone has no detached run"
    assert cli.main(["--repo", str(repo.path), "--abort"]) == 1
    assert "this clone has no detached run" in capsys.readouterr().err
    assert cli.main(["--repo", str(repo.path), "--attach", "nothing"]) == 1
