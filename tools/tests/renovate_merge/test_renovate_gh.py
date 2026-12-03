"""`renovate_merge.gh`: the arguments, working directory and time limit of a `gh` call, and which failures a read tries again."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from land_series.run import CommandFailed, Completed, TimedOut, ToolMissing
from renovate_merge import gh

REPO = Path("/checkout")


def _done(text: str = "out") -> Completed:
    return Completed(("gh",), 0, text.encode(), b"")


@pytest.fixture
def checked():
    with patch.object(gh, "checked", autospec=True) as checked:
        checked.return_value = _done()
        yield checked


class TestRead:
    def test_it_runs_gh_in_the_checkout_with_the_time_limit_and_returns_what_it_printed(self, checked):
        checked.return_value = _done("[1]")

        assert gh.read(REPO, "pr", "list") == "[1]"

        checked.assert_called_once_with(["gh", "pr", "list"], cwd=REPO, timeout=gh.GH_TIMEOUT_SECONDS)

    def test_a_transient_failure_is_tried_again_after_a_growing_pause(self, checked):
        flaky = CommandFailed(["gh", "api"], 1, "connection reset by peer")
        checked.side_effect = [flaky, flaky, _done("ok")]
        pauses: list[float] = []

        assert gh.read(REPO, "api", sleep=pauses.append) == "ok"

        assert checked.call_count == gh.READ_ATTEMPTS == 3
        assert pauses == [gh.READ_RETRY_SECONDS * 1, gh.READ_RETRY_SECONDS * 2]

    def test_it_gives_up_after_the_last_attempt_and_says_what_gh_printed(self, checked):
        checked.side_effect = CommandFailed(["gh", "api"], 1, "connection reset by peer")
        pauses: list[float] = []

        with pytest.raises(gh.GhError, match="connection reset by peer"):
            gh.read(REPO, "api", sleep=pauses.append)

        assert checked.call_count == gh.READ_ATTEMPTS
        assert len(pauses) == gh.READ_ATTEMPTS - 1

    def test_a_failure_that_is_not_transient_is_raised_at_once(self, checked):
        checked.side_effect = CommandFailed(["gh", "pr"], 1, "no pull requests match")
        pauses: list[float] = []

        with pytest.raises(gh.GhError, match="no pull requests match"):
            gh.read(REPO, "pr", sleep=pauses.append)

        assert checked.call_count == 1
        assert pauses == []

    def test_a_timeout_is_tried_again(self, checked):
        checked.side_effect = [TimedOut(["gh", "pr"], 120), _done("ok")]

        assert gh.read(REPO, "pr", sleep=lambda seconds: None) == "ok"

    def test_a_missing_gh_is_raised_at_once(self, checked):
        checked.side_effect = ToolMissing(["gh"])

        with pytest.raises(gh.GhError, match="not installed"):
            gh.read(REPO, "pr", sleep=lambda seconds: None)

        assert checked.call_count == 1


class TestTransient:
    @pytest.mark.parametrize("marker", sorted(gh.TRANSIENT_MARKERS))
    def test_each_marker_is_read_whatever_its_case(self, marker):
        assert gh._transient(CommandFailed(["gh"], 1, f"Error: {marker.upper()} while calling"))

    def test_a_failure_with_no_marker_is_not(self):
        assert not gh._transient(CommandFailed(["gh"], 1, "not found"))

    def test_a_timeout_is(self):
        assert gh._transient(TimedOut(["gh"], 1))

    def test_a_missing_program_is_not_even_when_its_message_has_a_marker(self):
        error = ToolMissing(["gh"])
        error.args = ("connection reset",)

        assert not gh._transient(error)


class TestChange:
    def test_it_runs_gh_in_the_checkout_with_the_time_limit(self, checked):
        checked.return_value = _done("merged")

        assert gh.change(REPO, "pr", "merge", "3") == "merged"

        checked.assert_called_once_with(["gh", "pr", "merge", "3"], cwd=REPO, timeout=gh.GH_TIMEOUT_SECONDS)

    def test_a_failure_is_never_repeated_and_its_message_is_one_line(self, checked):
        checked.side_effect = CommandFailed(["gh", "pr"], 1, "connection reset\n  by peer")

        with pytest.raises(gh.GhError, match=r"connection reset by peer"):
            gh.change(REPO, "pr", "merge")

        assert checked.call_count == 1
