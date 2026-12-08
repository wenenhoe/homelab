"""The progress console: what it groups, what it times, and that a pipe gets no escape codes."""

from __future__ import annotations

import io
from collections.abc import Callable

import pytest
from land_series.console import Console, duration, short_command

SHA = "b12a3f665a1a55f6e6e4792cf0eb46819d26bd87"


class Terminal(io.StringIO):
    """A stream that reports being a terminal."""

    def isatty(self) -> bool:
        return True


def ticking(step: float) -> Callable[[], float]:
    moments = iter(range(0, 10_000))
    return lambda: next(moments) * step


@pytest.fixture(autouse=True)
def ordinary_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)


@pytest.mark.parametrize(
    ("seconds", "text"),
    [pytest.param(2.14, "2.1s", id="seconds"), pytest.param(65, "1m05s", id="minutes"), pytest.param(600, "10m00s", id="ten-minutes")],
)
def test_a_duration_reads_in_seconds_then_minutes(seconds: float, text: str) -> None:
    assert duration(seconds) == text


def test_a_command_loses_uv_run_and_shows_a_commit_in_ten_characters() -> None:
    assert short_command(f"uv run python -m doc_scripts.check_project_scope --base {SHA}") == "doc_scripts.check_project_scope --base b12a3f665a"


def test_a_pipe_gets_the_words_grouped_by_commit_with_each_check_timed() -> None:
    stream = io.StringIO()
    console = Console(stream, clock=ticking(2))

    for message in [
        "applying every commit before any check runs",
        "commit 0001a: applying the patch on origin/main",
        "commit 0001a: running `pre-commit run --all-files`",
        "commit 0001b: applying the patch on origin/main plus the layers before it",
    ]:
        console.say(message)

    assert stream.getvalue().splitlines() == [
        "applying every commit before any check runs",
        "",
        "commit 0001a",
        "  • applying the patch on origin/main",
        "  ✓ pre-commit run --all-files  2.0s",
        "",
        "commit 0001b",
        "  • applying the patch on origin/main plus the layers before it",
    ]


def test_a_check_that_was_running_when_the_run_stopped_is_marked_failed() -> None:
    stream = io.StringIO()
    console = Console(stream, clock=ticking(1))

    console.say("commit 0001a: running `pre-commit run --all-files`")
    console.fail()

    assert stream.getvalue().splitlines()[-1] == "  ✗ pre-commit run --all-files  1.0s"


def test_a_job_that_reports_not_run_is_not_counted_as_passed() -> None:
    stream = io.StringIO()
    console = Console(stream, clock=ticking(1))

    console.say("commit 0001a: running `uv run python -m land_series.jobs doc-site` on the pull request's last commit")
    console.say("commit 0001a: not run: doc-site: Google Chrome is not installed")

    assert "✓" not in stream.getvalue()
    assert stream.getvalue().splitlines()[-1] == "  ! doc-site: Google Chrome is not installed  not run"


def test_a_remembered_check_counts_as_passed_and_says_how_long_ago() -> None:
    stream = io.StringIO()

    Console(stream).say("commit 0001a: `uv run pytest x` remembered, it passed on this state 3m ago")

    assert stream.getvalue().splitlines()[-1] == "  ✓ pytest x  remembered: it passed on this state 3m ago"


def test_a_skipped_check_says_why_without_a_time() -> None:
    stream = io.StringIO()

    Console(stream).say("commit 0001a: `uv run pytest x` skipped, CI would not run it for this pull request")

    assert stream.getvalue().splitlines()[-1] == "  - pytest x  CI would not run it for this pull request"


def test_a_terminal_gets_colour_and_a_pipe_or_no_color_gets_none(monkeypatch: pytest.MonkeyPatch) -> None:
    painted = Terminal()
    Console(painted).say("commit 0001a: applying the patch")
    piped = io.StringIO()
    Console(piped).say("commit 0001a: applying the patch")
    monkeypatch.setenv("NO_COLOR", "1")
    refused = Terminal()
    Console(refused).say("commit 0001a: applying the patch")

    assert "\x1b[" in painted.getvalue()
    assert "\x1b[" not in piped.getvalue()
    assert "\x1b[" not in refused.getvalue()


def test_the_summary_is_the_plain_words_on_a_pipe_and_aligned_on_a_terminal() -> None:
    rows = [("0001a", "kept as series/x", "docs: a"), ("0001b", "already in origin/main", "docs: b")]

    plain = Console(io.StringIO()).table(rows)
    aligned = Console(Terminal()).table(rows)

    assert plain == ["0001a  kept as series/x  docs: a", "0001b  already in origin/main  docs: b"]
    assert [line.count("docs") for line in aligned] == [1, 1]
    assert aligned[0].index("docs") == aligned[1].index("docs")


def test_a_pull_request_number_with_a_hash_is_a_group_of_its_own() -> None:
    stream = io.StringIO()
    console = Console(stream, clock=ticking(1))

    console.say("#12: waiting for the required checks")
    console.say("#12: merging")
    console.say("#13: merging")

    assert stream.getvalue().splitlines() == ["", "#12", "  • waiting for the required checks", "  • merging", "", "#13", "  • merging"]
