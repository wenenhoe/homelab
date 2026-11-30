"""Tests for ci.timing.report.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import pytest
import yaml
from ci.timing import report

TARGET = 600
GAIN_SECONDS = 30
GAIN_RATIO = 0.1


def recorded(**roles):
    return {"version": 1, "roles": {role: {"fingerprint": "f", "measured": "2026-11-01", "seconds": seconds} for role, seconds in roles.items()}}


def with_legs(state, role, *legs):
    state["roles"][role]["legs"] = [{"scenarios": list(scenarios), "jobs": 4, "seconds": seconds} for scenarios, seconds in legs]
    return state


def changes(state, table=None):
    return report.changes(state, table or {}, TARGET, GAIN_SECONDS, GAIN_RATIO)


class TestPack:
    def test_the_longest_scenario_goes_first_into_the_least_loaded_shard(self):
        assert report.pack({"a": 100, "b": 90, "c": 60, "d": 50}, 2) == [["a", "d"], ["b", "c"]]

    def test_the_heaviest_shard_comes_first(self):
        shards = report.pack({"big": 500, "s1": 100, "s2": 100, "s3": 100}, 2)
        assert shards[0] == ["big"]
        assert sorted(shards[1]) == ["s1", "s2", "s3"]

    def test_equal_times_are_placed_by_name_so_the_layout_is_stable(self):
        assert report.pack({"c": 10, "a": 10, "b": 10}, 3) == [["a"], ["b"], ["c"]]

    def test_one_shard_holds_everything(self):
        assert report.pack({"x": 1, "y": 2}, 1) == [["y", "x"]]


class TestChanges:
    def test_a_role_within_the_target_and_not_split_is_left_alone(self):
        assert changes(recorded(small={"a": 100, "b": 100})) == []

    def test_an_unsplit_role_past_the_target_is_proposed_in_enough_shards(self):
        (change,) = changes(recorded(slow={"a": 500, "b": 400, "c": 300, "d": 200}))
        assert (change.role, len(change.current), len(change.proposed), change.why) == ("slow", 1, 3, "longest leg is past the target")
        assert (change.current_longest, change.proposed_longest) == (1400, 500)

    def test_the_slowest_scenario_is_reported_as_the_floor_a_split_cannot_pass(self):
        (change,) = changes(recorded(slow={"huge": 1500, "a": 400, "b": 400, "c": 400}))
        assert change.floor == 1500
        assert change.proposed_longest == 1500

    def test_a_role_whose_one_scenario_is_over_the_target_is_not_proposed_when_no_split_helps(self):
        assert changes(recorded(one={"only": 900})) == []

    def test_a_split_that_is_unevenly_loaded_is_repacked_at_the_same_leg_count(self):
        state = recorded(r={"a": 300, "b": 250, "c": 200, "d": 150})
        (change,) = changes(state, {"r": [["a", "b"], ["c", "d"]]})
        assert change.why == "legs are unevenly loaded"
        assert (change.current_longest, change.proposed_longest) == (550, 450)
        assert len(change.proposed) == 2

    def test_a_split_that_is_a_little_uneven_is_left_alone(self):
        assert changes(recorded(r={"a": 300, "b": 290, "c": 280, "d": 270}), {"r": [["a", "d"], ["b", "c"]]}) == []

    def test_a_gain_below_the_seconds_threshold_is_left_alone_even_when_large_in_proportion(self):
        state = recorded(r={"a": 30, "b": 20, "c": 10, "d": 10})
        assert report.changes(state, {"r": [["a", "b"], ["c", "d"]]}, 60, GAIN_SECONDS, GAIN_RATIO) == []

    def test_a_split_role_that_fits_the_target_in_fewer_legs_is_proposed_in_fewer(self):
        (change,) = changes(recorded(r={"a": 100, "b": 100, "c": 100}), {"r": [["a"], ["b"], ["c"]]})
        assert change.why == "fewer legs fit the target"
        assert len(change.proposed) == 1

    def test_a_role_missing_a_scenario_the_table_lists_is_skipped_until_it_is_measured_again(self):
        assert changes(recorded(r={"a": 900, "b": 900}), {"r": [["a"], ["b"], ["c"]]}) == []

    def test_a_role_with_no_timings_is_skipped(self):
        assert changes(recorded(r={})) == []


class TestEstimate:
    def test_a_leg_of_one_scenario_is_that_scenarios_time(self):
        assert report.estimate(["a"], {"a": 120}, 3.0) == 120

    def test_a_leg_with_no_observed_speedup_is_its_sum(self):
        assert report.estimate(["a", "b"], {"a": 100, "b": 50}, None) == 150

    def test_the_sum_is_cut_by_the_speedup_but_never_below_the_slowest_scenario(self):
        assert report.estimate(["a", "b", "c"], {"a": 100, "b": 100, "c": 100}, 2.0) == 150
        assert report.estimate(["a", "b", "c"], {"a": 300, "b": 10, "c": 10}, 2.0) == 300

    def test_the_speedup_counts_for_no_more_than_the_scenarios_that_can_run_at_once(self):
        assert report.estimate(["a", "b"], {"a": 100, "b": 100}, 5.0) == 100

    def test_a_speedup_under_one_is_not_a_slowdown_to_plan_on(self):
        assert report.estimate(["a", "b"], {"a": 100, "b": 50}, 0.8) == 150


class TestSpeedup:
    def test_it_is_the_median_of_alone_summed_over_whole_for_legs_of_two_or_more(self):
        state = with_legs(recorded(r={"a": 100, "b": 100, "c": 100, "d": 100, "e": 50}), "r", (("a", "b"), 100), (("c", "d"), 200), (("e",), 10))
        assert report.speedup(state["roles"]["r"]) == 1.5

    def test_a_role_with_no_such_leg_has_none(self):
        assert report.speedup(recorded(r={"a": 1})["roles"]["r"]) is None
        assert report.speedup(with_legs(recorded(r={"a": 9}), "r", (("a",), 5))["roles"]["r"]) is None


class TestChangesFromLegTimes:
    def test_a_role_that_fits_the_target_side_by_side_is_not_split_though_its_sum_is_past_it(self):
        state = with_legs(recorded(r={"a": 200, "b": 150, "c": 100}), "r", (("a", "b", "c"), 230))
        assert report.changes(state, {}, 300, GAIN_SECONDS, GAIN_RATIO) == []

    def test_a_role_held_up_by_one_slow_scenario_is_not_split_for_a_gain_below_the_margin(self):
        state = with_legs(recorded(r={"huge": 400, "a": 100, "b": 100, "c": 100}), "r", (("huge", "a", "b", "c"), 410))
        assert report.changes(state, {}, 300, GAIN_SECONDS, GAIN_RATIO) == []

    def test_a_role_no_layout_fits_takes_the_fewest_legs_that_reach_the_best_time(self):
        state = recorded(r={"huge": 400, "a": 50, "b": 50, "c": 50})
        (change,) = report.changes(state, {}, 300, GAIN_SECONDS, GAIN_RATIO)
        assert change.proposed_longest == 400
        assert len(change.proposed) == 2

    def test_a_split_role_that_fits_side_by_side_in_fewer_legs_is_proposed_in_fewer(self):
        state = with_legs(recorded(r={"a": 200, "b": 200, "c": 200}), "r", (("a", "b"), 190), (("c",), 200))
        (change,) = report.changes(state, {"r": [["a", "b"], ["c"]]}, 300, GAIN_SECONDS, GAIN_RATIO)
        assert (change.why, len(change.proposed)) == ("fewer legs fit the target", 1)
        assert change.proposed_longest <= 300


class TestTableText:
    def test_a_proposal_is_in_the_tables_own_format(self):
        (change,) = changes(recorded(slow={"a": 500, "b": 400, "c": 300, "d": 200}))
        assert yaml.safe_load(report.table_text([change])) == {"slow": [["a"], ["c", "d"], ["b"]]}

    def test_a_role_that_needs_one_leg_becomes_a_comment_since_the_table_lists_only_split_roles(self):
        (change,) = changes(recorded(r={"a": 100, "b": 100}), {"r": [["a"], ["b"]]})
        assert report.table_text([change]) == "# r: one leg, remove it from the table\n"

    def test_no_change_is_no_text(self):
        assert report.table_text([]) == ""


class TestMarkdown:
    def test_with_nothing_to_change_it_says_so_and_counts_what_was_measured(self):
        text = report.markdown(recorded(a={"x": 1}), ["a", "b"], [], TARGET)
        assert "1 of 2 roles measured" in text
        assert "Not measured yet: b." in text
        assert "within the thresholds" in text

    def test_a_change_is_a_row_with_the_legs_and_longest_leg_before_and_after(self):
        (change,) = changes(recorded(slow={"a": 500, "b": 400, "c": 300, "d": 200}))
        text = report.markdown(recorded(slow={"a": 500, "b": 400, "c": 300, "d": 200}), ["slow"], [change], TARGET)
        assert "| slow | 1 | 23m20s | — | 3 | 8m20s | 8m20s | longest leg is past the target |" in text

    def test_a_change_shows_the_longest_whole_leg_of_the_current_table_when_every_leg_has_one(self):
        state = with_legs(recorded(r={"a": 300, "b": 250, "c": 200, "d": 150}), "r", (("a", "b"), 400), (("c", "d"), 220))
        (change,) = changes(state, {"r": [["a", "b"], ["c", "d"]]})
        assert change.parallel_longest == 400
        assert "| r | 2 | 6m11s | 6m40s |" in report.markdown(state, ["r"], [change], TARGET)

    def test_the_longest_whole_leg_is_left_out_when_a_leg_of_the_table_was_not_timed_as_one(self):
        state = with_legs(recorded(r={"a": 300, "b": 250, "c": 200, "d": 150}), "r", (("a", "b"), 400))
        (change,) = changes(state, {"r": [["a", "b"], ["c", "d"]]})
        assert change.parallel_longest is None

    def test_a_leg_matches_the_table_whatever_order_its_scenarios_are_in(self):
        state = with_legs(recorded(r={"a": 300, "b": 250, "c": 200, "d": 150}), "r", (("b", "a"), 400), (("d", "c"), 220))
        (change,) = changes(state, {"r": [["a", "b"], ["c", "d"]]})
        assert change.parallel_longest == 400

    def test_every_recorded_leg_is_a_row_with_its_scenarios_alone_summed_against_its_whole_time(self):
        state = with_legs(recorded(r={"a": 300, "b": 250}), "r", (("a", "b"), 275))
        text = report.markdown(state, ["r"], [], TARGET)
        assert "| r | a, b | 9m10s | 4m35s (-j 4) | 2.0x |" in text

    def test_a_table_of_legs_follows_the_change_table_too(self):
        state = with_legs(recorded(slow={"a": 500, "b": 400, "c": 300, "d": 200}), "slow", (("a", "b", "c", "d"), 900))
        (change,) = changes(state)
        text = report.markdown(state, ["slow"], [change], TARGET)
        assert "| slow | a, b, c, d | 23m20s | 15m00s (-j 4) | 1.6x |" in text

    def test_with_no_leg_times_there_is_no_leg_table(self):
        assert "Whole leg" not in report.markdown(recorded(a={"x": 1}), ["a"], [], TARGET)

    @pytest.mark.parametrize(("seconds", "expected"), [(0, "0m00s"), (65, "1m05s"), (600, "10m00s")])
    def test_minutes_pads_the_seconds(self, seconds, expected):
        assert report.minutes(seconds) == expected


class TestMain:
    def test_it_prints_the_report_and_writes_the_proposal_only_when_something_changes(self, root, monkeypatch, capsys):
        monkeypatch.setattr(report.molecule_shards, "load_table", lambda _root: {})
        monkeypatch.setattr(report.molecule_scope, "role_names", lambda _root: ["slow"])
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        report.state.save(root / "s.json", recorded(slow={"a": 500, "b": 400, "c": 300, "d": 200}))
        assert report.main(["--state", str(root / "s.json"), "--target-seconds", str(TARGET), "--proposal", str(root / "p.yml")]) == 0
        assert "| slow |" in capsys.readouterr().out
        assert yaml.safe_load((root / "p.yml").read_text()) == {"slow": [["a"], ["c", "d"], ["b"]]}

    def test_a_table_that_disagrees_with_the_tree_fails_the_run(self, root, monkeypatch, capsys):
        def broken(_root):
            raise report.molecule_shards.ShardError("x must list at least two shards")

        monkeypatch.setattr(report.molecule_shards, "load_table", broken)
        assert report.main(["--state", str(root / "s.json")]) == 1
        assert "x must list at least two shards" in capsys.readouterr().err
