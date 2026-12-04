"""Tests for ci.timing.profile.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from ci.timing import profile

RECAP = """\
TASKS RECAP ********************************************************************
Friday 04 December 2026  06:01:13 +0000 (0:00:00.256)       0:00:00.697 *******
===============================================================================
{rows}
INFO     [default > prepare] Executed: Successful
"""


def block(*rows: str) -> str:
    return RECAP.format(rows="\n".join(rows))


class TestParse:
    def test_a_task_is_attributed_to_the_scenario_header_above_it(self):
        text = "--- bind9: default ---\n" + block("Install dnsutils ---------------- 60.25s")
        assert profile.parse(text) == {("bind9", "default"): {"Install dnsutils": 60.25}}

    def test_the_result_after_a_scenario_name_is_not_part_of_it(self):
        text = "--- bind9: default (FAILED) ---\n" + block("Install dnsutils ---- 1.00s")
        assert list(profile.parse(text)) == [("bind9", "default")]

    def test_a_task_in_two_playbooks_of_one_scenario_is_summed(self):
        text = "--- bind9: default ---\n" + block("Wait ---- 1.50s") + block("Wait ---- 2.00s")
        assert profile.parse(text)[("bind9", "default")] == {"Wait": 3.5}

    def test_the_same_task_in_two_scenarios_stays_apart(self):
        text = "--- a: x ---\n" + block("T ---- 1.00s") + "--- b: y ---\n" + block("T ---- 2.00s")
        assert profile.parse(text) == {("a", "x"): {"T": 1.0}, ("b", "y"): {"T": 2.0}}

    def test_a_line_that_looks_like_a_task_outside_a_recap_is_ignored(self):
        text = "--- a: x ---\nsomething ---- 9.00s\n" + block("T ---- 1.00s") + "after ---- 8.00s\n"
        assert profile.parse(text) == {("a", "x"): {"T": 1.0}}

    def test_a_recap_before_any_scenario_header_is_ignored(self):
        assert profile.parse(block("T ---- 1.00s")) == {}

    def test_colour_codes_do_not_hide_a_line(self):
        text = "--- a: x ---\n\x1b[0mTASKS RECAP ********\n\x1b[1mT ---- 1.00s\x1b[0m\n"
        assert profile.parse(text) == {("a", "x"): {"T": 1.0}}


class TestMarkdown:
    def test_the_slowest_task_comes_first_and_the_list_is_cut_at_top(self):
        table = profile.markdown({("a", "x"): {"fast": 1.0, "slow": 9.0, "mid": 5.0}}, 2)
        assert table.index("slow") < table.index("mid")
        assert "fast" not in table
        assert "(2 of 3)" in table

    def test_a_pipe_in_a_task_name_does_not_split_the_cell(self):
        assert "a \\| b" in profile.markdown({("a", "x"): {"a | b": 1.0}}, 5)

    def test_a_log_with_no_profile_says_so(self):
        assert "No `profile_tasks` output" in profile.markdown({}, 5)
