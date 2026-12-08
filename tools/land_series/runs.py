"""A run that goes on without a terminal: what it says is recorded as events, and a terminal that attaches later renders them as it would have live.

`--detach` starts the same command in its own session, which writes to `<git dir>/land-series/runs/<id>/events.jsonl` instead of the
screen. Nothing the run shows is lost to a closed terminal: `--attach` reads the log from its start, draws each progress line with the
time it took then, goes on following it, and answers the run's questions (the stop list, a merge) on the attached terminal. `--status`
says where a run is, and `--abort` stops it. The run asks nobody but an attached terminal, so one with a question waits.

Everything here is the same user's: the log and the answers are files in the clone's git directory, readable and writable by that user only.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from land_series.console import Console, duration
from land_series.live import Display, LiveBlock
from land_series.manifest import Pull
from land_series.review import PROMPT, Stop, page_text, summary, visible

RUNS = "runs"
EVENTS = "events.jsonl"
META = "meta.json"
CHILD_LOG = "child.log"
ANSWERS = "answers"
POLL_SECONDS = 0.5
DISPLAY_INTERVAL_SECONDS = 0.25
KEEP_RUNS = 10
MERGE_PROMPT = "Review it, then type 'yes' to merge: "
REVIEW_PROMPT = "Review it (r opens the review command), then type 'yes' to push: "
ABORTED = 143
DIED = 1


class RunError(Exception):
    """A run cannot be started, found or stopped."""


def runs_dir(common_dir: Path) -> Path:
    return common_dir / "land-series" / RUNS


def new_run_id(now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> str:
    return f"{now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text())
    except OSError, ValueError:
        return {}


class EventLog:
    """The events of one run, one JSON object a line. Only the run appends; anyone reads."""

    def __init__(self, directory: Path, clock: Callable[[], float] = time.time) -> None:
        self.directory = directory
        self._clock = clock

    @property
    def path(self) -> Path:
        return self.directory / EVENTS

    def append(self, event_type: str, /, **fields: Any) -> None:
        line = json.dumps({"t": event_type, "ts": self._clock(), **fields}, ensure_ascii=False)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def read(self, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """The events after byte `offset` and the offset to continue from; a half-written last line waits for the next read."""
        try:
            with self.path.open("rb") as handle:
                handle.seek(offset)
                data = handle.read()
        except OSError:
            return [], offset
        complete = data[: data.rfind(b"\n") + 1]
        events = [json.loads(line) for line in complete.decode("utf-8", errors="replace").splitlines() if line.strip()]
        return events, offset + len(complete)


class Recorder:
    """What a run uses in place of the screen and the keyboard: it records what it shows and waits for what it asks."""

    def __init__(
        self,
        directory: Path,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.log = EventLog(directory, wall)
        self._answers = directory / ANSWERS
        self._sleep = sleep
        self._clock = clock
        self._asked = 0
        self._started = clock()
        self._last_display = float("-inf")

    def say(self, message: str) -> None:
        self.log.append("say", m=message)

    def fail(self) -> None:
        self.log.append("fail")

    def say_done(self, message: str) -> None:
        self.log.append("done", m=message)

    def elapsed(self) -> str:
        return duration(self._clock() - self._started)

    def table(self, rows: Sequence[tuple[str, str, str]]) -> list[str]:
        """Rows are recorded and laid out where they are read, so a terminal's width and colour decide how they look."""
        self.log.append("table", rows=[list(row) for row in rows])
        return []

    def display(self, lines: Sequence[str]) -> None:
        """A live block is worth reading only as it changes, so a burst of them is recorded as its first; erasing is always recorded."""
        now = self._clock()
        if lines and now - self._last_display < DISPLAY_INTERVAL_SECONDS:
            return
        self._last_display = now
        self.log.append("display", lines=list(lines))

    def out(self, text: str) -> None:
        self.log.append("out", m=text)

    def err(self, text: str) -> None:
        self.log.append("err", m=text)

    def claim(self, series: str, slugs: Sequence[str]) -> None:
        """Say which series this run works on and which branches it will leave, so a run started beside it can see them taken."""
        self.log.append("claim", series=series, slugs=list(slugs))

    def end(self, status: int) -> None:
        self.log.append("end", status=status)

    def _ask(self, **question: Any) -> str:
        self._asked += 1
        number = self._asked
        self._answers.mkdir(exist_ok=True)
        self.log.append("ask", n=number, **question)
        answer = self._answers / str(number)
        while not answer.exists():
            self._sleep(POLL_SECONDS)
        return answer.read_text().strip()

    def ask_stops(self, stops: Sequence[Stop]) -> bool:
        """The stop list, once for the whole series: the summary and the diff go to whoever attaches, who answers `yes` or anything else."""
        text = "\n".join(f"commit {stop.layer.id}: {stop.layer.subject.replace(chr(10), ' ')}\n{stop.diff}" for stop in stops)
        return self._ask(kind="stops", summary=summary(stops), diff=visible(text)) == "yes"

    def ask_review(self, pull: Pull, lines: Sequence[str], command: Sequence[str], cwd: Path) -> bool:
        """Whether the maintainer approves pushing the pull request's kept branch; an attach may run `command`, the clone's review command, first."""
        return self._ask(kind="review", text=list(lines), command=list(command), cwd=str(cwd)) == "yes"

    def ask_merge(self, pull: Pull, url: str, advice: Sequence[str] = ()) -> bool:
        commits = f", {len(pull.layers)} commits" if len(pull.layers) > 1 else ""
        text = [f"Pull request {pull.number} ({pull.title}{commits}): its checks passed.", f"  {url}", *advice]
        return self._ask(kind="merge", text=text) == "yes"


def start(
    repo_common: Path,
    argv: Sequence[str],
    cwd: Path,
    spawn: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
    now: Callable[[], datetime] | None = None,
) -> str:
    """Run `argv` (the command line without `--detach`) in a session of its own and return the run's id.

    Runs go side by side; the run itself refuses a series whose branches another going run holds (`claimed_by`).
    """
    directory = runs_dir(repo_common) / (new_run_id(now) if now else new_run_id())
    directory.mkdir(parents=True, mode=0o700)
    (directory / ANSWERS).mkdir(mode=0o700)
    command = [sys.executable, "-m", "land_series", *argv, "--run-dir", str(directory)]
    with (directory / CHILD_LOG).open("wb") as child_log:
        child = spawn(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=child_log, stderr=child_log, start_new_session=True)
    (directory / META).write_text(json.dumps({"pid": child.pid, "argv": list(argv), "started": time.time(), "cwd": str(cwd)}))
    prune(repo_common)
    return directory.name


@dataclass(frozen=True)
class RunInfo:
    id: str
    directory: Path
    state: str  # running, waiting (on an answer), finished, died, aborted
    status: int | None
    step: str
    asking: str
    started: float
    series: str = ""
    slugs: tuple[str, ...] = ()


def _alive(pid: int, directory: Path) -> bool:
    """Whether `pid` is this run's process: alive, and its command line names the run's directory, so a reused pid is not taken for it."""
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # `-ww` lifts the width limit `ps` puts on a line when its output is not a terminal, which would cut a run's long command line short.
    shown = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", "args="], capture_output=True, text=True, check=False)
    return shown.returncode == 0 and str(directory) in shown.stdout


def inspect(directory: Path) -> RunInfo:
    meta = _read_json(directory / META)
    events, _ = EventLog(directory).read()
    step, asking, end, series, slugs = "", "", None, "", ()
    answered = {event["n"] for event in events if event["t"] == "answer"}
    for event in events:
        if event["t"] == "say":
            step = event["m"]
        elif event["t"] == "ask" and event["n"] not in answered:
            asking = {"stops": "the stop list", "merge": "a merge", "review": "a review"}.get(event["kind"], event["kind"])
        elif event["t"] == "answer":
            asking = ""
        elif event["t"] == "claim":
            series, slugs = event["series"], tuple(event["slugs"])
        elif event["t"] == "end":
            end = event
    started = meta.get("started", 0.0)
    if end is not None:
        state = "aborted" if end.get("aborted") else "finished"
        return RunInfo(directory.name, directory, state, end["status"], step, "", started, series, slugs)
    if not meta or not _alive(meta["pid"], directory):
        return RunInfo(directory.name, directory, "died", None, step, "", started, series, slugs)
    return RunInfo(directory.name, directory, "waiting" if asking else "running", None, step, asking, started, series, slugs)


def list_runs(repo_common: Path) -> list[RunInfo]:
    """The runs of this clone, the newest first."""
    root = runs_dir(repo_common)
    if not root.is_dir():
        return []
    return [inspect(path) for path in sorted((entry for entry in root.iterdir() if entry.is_dir()), reverse=True)]


GOING = frozenset({"running", "waiting"})


def claimed_by(repo_common: Path, own: Path | None, slugs: Sequence[str]) -> list[tuple[str, RunInfo]]:
    """The slugs among `slugs` that another run still going has claimed, each with that run."""
    wanted = set(slugs)
    return [(slug, run) for run in list_runs(repo_common) if run.state in GOING and run.directory != own for slug in run.slugs if slug in wanted]


def find(repo_common: Path, run_id: str | None) -> RunInfo:
    """The run named by (the start of) `run_id`; with none named, the one that is going, else the newest. Several going is for the caller to choose between."""
    runs = list_runs(repo_common)
    if not runs:
        raise RunError("this clone has no detached run")
    if run_id is None:
        going = [run for run in runs if run.state in GOING]
        if len(going) > 1:
            raise RunError("more than one run is going; name one of: " + ", ".join(run.id for run in going))
        return going[0] if going else runs[0]
    matches = [run for run in runs if run.id == run_id or run.id.startswith(run_id)]
    if len(matches) != 1:
        raise RunError(f"{run_id!r} names {'no run' if not matches else 'more than one run'} of this clone")
    return matches[0]


def prune(repo_common: Path) -> None:
    """Keep the newest runs and every one that is not over."""
    for run in list_runs(repo_common)[KEEP_RUNS:]:
        if run.state not in GOING:
            shutil.rmtree(run.directory, ignore_errors=True)


def describe(runs: Sequence[RunInfo], now: float | None = None) -> list[str]:
    """One line a run, newest first, with the step it is at and what it waits for: for the newest, and for each that is going."""
    moment = time.time() if now is None else now
    lines = []
    for position, run in enumerate(runs[:5]):
        status = f" (exit {run.status})" if run.status is not None else ""
        asked = f", waiting for you: {run.asking}" if run.asking else ""
        named = f"  {run.series}" if run.series else ""
        lines.append(f"{run.id}{named}  {run.state}{status}{asked}  started {duration(moment - run.started)} ago")
        if (position == 0 or run.state in GOING) and run.step:
            lines.append(f"  at: {run.step}")
    return lines


def abort(info: RunInfo) -> str:
    """Stop a run that is going: its whole session gets SIGTERM, as Ctrl-C would stop the same command, and the log says so."""
    if info.state not in GOING:
        raise RunError(f"run {info.id} is not going ({info.state})")
    pid = _read_json(info.directory / META)["pid"]
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError as error:
        raise RunError(f"cannot stop run {info.id}: {error}") from error
    EventLog(info.directory).append("end", status=ABORTED, aborted=True)
    return f"run {info.id} was stopped; a pull request it left open stays open, and `--land` continues from it"


def attach(
    directory: Path,
    stream: TextIO,
    stdout: TextIO,
    *,
    answer: Callable[[str], str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    page: Callable[[str], None] = page_text,
    remove: bool = True,
) -> int:
    """Draw a run from its start and follow it to its end; return the status it ended with, or 130 when the terminal leaves it.

    `answer(prompt)` reads a reply when the run asks, and is None where there is no keyboard, which leaves the run waiting. A run that ended
    with status 0 has nothing left to read once it has been drawn, so its directory is deleted unless `remove` is False; one that failed,
    died or was aborted is kept, with its log and `child.log`, until it is pruned.
    """
    clock = [0.0]
    console = Console(stream, clock=lambda: clock[0])
    display = LiveBlock(stream).show
    log = EventLog(directory)
    offset, answered = 0, set()
    try:
        while True:
            events, offset = log.read(offset)
            for position, event in enumerate(events):
                clock[0] = event["ts"]
                status = _show(event, events[position + 1 :], console, display, stream, stdout, directory, answer, answered, page)
                if status is not None:
                    if status == 0 and remove:
                        shutil.rmtree(directory, ignore_errors=True)
                    return status
            if not events:
                if offset and not log.path.exists():  # another terminal drew it to a clean end and deleted it
                    print(f"run {directory.name} finished and was cleaned up", file=stream)
                    return 0
                info = inspect(directory)
                if info.state == "died":
                    console.fail()
                    print(f"land_series: the run stopped without finishing; see {directory / CHILD_LOG}", file=stream)
                    return DIED
                sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        display([])
        print(f"\ndetached; run {directory.name} goes on. `--attach` returns to it, `--abort` stops it.", file=stream)
        return 130


def _show(
    event: Mapping[str, Any],
    later: Sequence[Mapping[str, Any]],
    console: Console,
    display: Display,
    stream: TextIO,
    stdout: TextIO,
    directory: Path,
    answer: Callable[[str], str] | None,
    answered: set[int],
    page: Callable[[str], None],
) -> int | None:
    kind = event["t"]
    if kind == "say":
        console.say(event["m"])
    elif kind == "fail":
        console.fail()
    elif kind == "done":
        console.say_done(event["m"])
    elif kind == "table":
        for line in console.table([tuple(row) for row in event["rows"]]):
            print(line, file=stdout)
    elif kind == "display":
        if not any(next_event["t"] in {"display", "say"} for next_event in later):  # catching up, only the last block is worth drawing
            display(event["lines"])
    elif kind == "out":
        print(event["m"], file=stdout)
    elif kind == "err":
        print(event["m"], file=stream)
    elif kind == "answer":
        answered.add(event["n"])
    elif kind == "ask" and event["n"] not in answered and not any(next_event["t"] == "answer" and next_event["n"] == event["n"] for next_event in later):
        display([])
        _ask(event, directory, answer, stdout, page)
    elif kind == "end":
        display([])
        return int(event["status"])
    return None


def _ask(event: Mapping[str, Any], directory: Path, answer: Callable[[str], str] | None, stdout: TextIO, page: Callable[[str], None]) -> None:
    """Put the run's question to the terminal and write the reply where the run reads it; with no keyboard it stays asked."""
    if answer is None:
        return
    if event["kind"] == "stops":
        print("\n".join(event["summary"]), end="\n\n", file=stdout)
        while (reply := answer(PROMPT).strip()) == "v":
            page(event["diff"])
        text = "yes" if reply == "yes" else "no"
    elif event["kind"] == "review":
        print("\n".join(event["text"]), file=stdout)
        while (reply := answer(REVIEW_PROMPT).strip()) == "r" and event["command"]:
            subprocess.run(event["command"], cwd=event["cwd"], check=False)
        text = "yes" if reply == "yes" else "no"
    else:
        print("\n".join(event["text"]), file=stdout)
        text = "yes" if answer(MERGE_PROMPT).strip() == "yes" else "no"
    EventLog(directory).append("answer", n=event["n"])
    (directory / ANSWERS / str(event["n"])).write_text(text)
