"""Tests for ci.timing.trial.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import pytest
from ci.timing import trial

TABLE = """### Molecule scenario timings

| Role | Scenario | Seconds | Result |
| :--- | :--- | ---: | :--- |
| apt | default | 100 | passed |
| cd_agent | default | 200 | FAILED |
"""


def make_role(root, name, scenarios=("default",)):
    for scenario in scenarios:
        path = root / "ansible/roles" / name / "molecule" / scenario
        path.mkdir(parents=True)
        (path / "molecule.yml").write_text("---\n")


def write_run(directory, stem, status, seconds, table="", log=""):
    with (directory / "modes.tsv").open("a") as fh:
        fh.write(f"{stem}\t{status}\t{seconds}\n")
    (directory / f"{stem}.table").write_text(table)
    (directory / f"{stem}.log").write_text(log)


class TestParseRoles:
    def test_roles_with_scenarios_come_back_in_order(self, root):
        make_role(root, "apt")
        make_role(root, "cd_agent", ("default", "invalid_input"))
        assert trial.parse_roles("cd_agent  apt", root) == ["cd_agent", "apt"]

    @pytest.mark.parametrize("text", ["", "   "], ids=["empty", "blank"])
    def test_no_role_is_refused(self, root, text):
        with pytest.raises(trial.TrialError, match="at least one role"):
            trial.parse_roles(text, root)

    @pytest.mark.parametrize("name", ["../apt", "apt;ls", "$HOME", "-j"], ids=["path", "command", "variable", "option"])
    def test_a_name_that_is_not_a_role_is_refused(self, root, name):
        with pytest.raises(trial.TrialError, match="is not a role name"):
            trial.parse_roles(name, root)

    def test_a_role_without_scenarios_is_refused(self, root):
        (root / "ansible/roles/plain").mkdir(parents=True)
        with pytest.raises(trial.TrialError, match="role plain has no Molecule scenario"):
            trial.parse_roles("plain", root)

    def test_a_role_named_twice_is_refused(self, root):
        make_role(root, "apt")
        with pytest.raises(trial.TrialError, match="named twice"):
            trial.parse_roles("apt apt", root)


class TestParseRepeats:
    @pytest.mark.parametrize(("text", "count"), [("1", 1), ("5", 5), (" 3 ", 3)], ids=["first", "last", "padded"])
    def test_a_count_in_range_is_taken(self, text, count):
        assert trial.parse_repeats(text) == count

    @pytest.mark.parametrize("text", ["0", "6", "-1", "two", "", "1.5"], ids=["zero", "over", "negative", "word", "empty", "fraction"])
    def test_a_count_out_of_range_is_refused(self, text):
        with pytest.raises(trial.TrialError, match="from 1 to 5"):
            trial.parse_repeats(text)


class TestParseTable:
    def test_each_row_of_the_scripts_table_is_read(self):
        assert trial.parse_table(TABLE) == [("apt", "default", 100, "passed"), ("cd_agent", "default", 200, "FAILED")]

    def test_text_that_is_not_the_table_is_ignored(self):
        assert trial.parse_table("--- apt: default ---\nTASK [x]\n| not | a | row |\n") == []


class TestFailureLines:
    LOG = """--- dependencies: apt: default ---
--- apt: default (passed) ---
fatal: [x]: FAILED! => ignored and then rescued
--- cd_agent: default (FAILED) ---
TASK [verify]
fatal: [instance]: FAILED! => {"msg": "no such unit"}
CRITICAL Ansible return code was 2
"""

    def test_each_message_is_named_for_the_scenario_it_came_from(self):
        assert [section for section, _ in trial.failure_lines(self.LOG)] == ["apt: default", "cd_agent: default", "cd_agent: default"]

    def test_the_message_is_the_trimmed_line(self):
        assert trial.failure_lines("--- a: b ---\n   CRITICAL boom  \n") == [("a: b", "CRITICAL boom")]

    def test_a_serial_heading_without_a_result_names_the_scenario(self):
        assert trial.failure_lines("--- cd_agent: default ---\nfatal: [x]\n")[0][0] == "cd_agent: default"

    def test_a_scenario_that_prints_many_failures_is_cut_off(self):
        log = "--- a: b ---\n" + "fatal: x\n" * 20
        assert len(trial.failure_lines(log)) == trial.MAX_FAILURE_LINES

    def test_a_long_line_is_cut_off(self):
        ((_, line),) = trial.failure_lines("--- a: b ---\nfatal: " + "x" * 1000 + "\n")
        assert len(line) == trial.MAX_LINE_LENGTH

    def test_a_line_before_any_heading_has_no_section(self):
        assert trial.failure_lines("fatal: early\n") == [("", "fatal: early")]


class TestRender:
    def passing(self, directory):
        passed = "| Role | Scenario | Seconds | Result |\n| :--- | :--- | ---: | :--- |\n| apt | default | {} | passed |\n"
        write_run(directory, "serial", 0, 400, passed.format(100))
        write_run(directory, "j2", 0, 200, passed.format(150))
        write_run(directory, "j4", 0, 100, passed.format(180))

    def test_wall_time_and_speedup_are_given_for_each_mode(self, root):
        self.passing(root)
        text, ok = trial.render(root, 2, "4 CPUs")
        assert ok
        assert "| serial | 400 s |  | 1 | 0 | 0 |" in text
        assert "| -j 2 | 200 s | 2.00x | 1 | 0 | 0 |" in text
        assert "| -j 4 | 100 s | 4.00x | 1 | 0 | 0 |" in text

    def test_each_scenarios_time_in_every_mode_is_on_one_row(self, root):
        self.passing(root)
        text, _ = trial.render(root, 1, "4 CPUs")
        assert "| apt | default | 100 s | 150 s | 180 s |" in text

    def test_the_repeat_and_runner_head_the_report(self, root):
        self.passing(root)
        text, _ = trial.render(root, 3, "4 CPUs, image 20261101.1")
        assert text.startswith("## Repeat 3: 4 CPUs, image 20261101.1\n")

    def test_a_failed_scenario_fails_the_run_and_its_messages_are_listed(self, root):
        write_run(root, "serial", 1, 300, TABLE, "--- cd_agent: default ---\nfatal: [i]: FAILED! => {}\n")
        write_run(root, "j2", 0, 100, "")
        write_run(root, "j4", 0, 100, "")
        text, ok = trial.render(root, 1, "4 CPUs")
        assert not ok
        assert "| serial | 300 s |  | 2 | 1 | 1 |" in text
        assert "| cd_agent | default | 200 s **FAILED** | — | — |" in text
        assert "Failure messages, serial" in text
        assert "[cd_agent: default] fatal: [i]: FAILED! => {}" in text

    def test_a_mode_that_passed_lists_no_messages(self, root):
        self.passing(root)
        (root / "j2.log").write_text("--- apt: default ---\nfatal: [x]: FAILED! => rescued\n")
        text, _ = trial.render(root, 1, "4 CPUs")
        assert "Failure messages" not in text

    def test_a_mode_with_no_record_fails_the_run(self, root):
        write_run(root, "serial", 0, 400, "")
        text, ok = trial.render(root, 1, "4 CPUs")
        assert not ok
        assert "| -j 2 | no result |" in text
        assert "| -j 4 | no result |" in text

    def test_a_zero_exit_with_a_failed_row_still_fails_the_run(self, root):
        write_run(root, "serial", 0, 10, TABLE)
        write_run(root, "j2", 0, 10, "")
        write_run(root, "j4", 0, 10, "")
        assert not trial.render(root, 1, "4 CPUs")[1]


class TestMain:
    def test_plan_writes_the_roles_and_the_repeat_numbers(self, monkeypatch, capsys):
        monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
        assert trial.main(["plan", "--roles", "apt docker", "--repeats", "2"]) == 0
        assert capsys.readouterr().out.splitlines() == ["roles=apt docker", "repeats=[1,2]"]

    def test_plan_refuses_an_unknown_role(self, monkeypatch, capsys):
        monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
        assert trial.main(["plan", "--roles", "no_such_role", "--repeats", "1"]) == 1
        assert "no Molecule scenario" in capsys.readouterr().err

    def test_report_exits_1_for_a_failed_run_and_writes_the_summary(self, root, monkeypatch, tmp_path_factory):
        summary = tmp_path_factory.mktemp("summary") / "summary.md"
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        write_run(root, "serial", 1, 10, TABLE)
        write_run(root, "j2", 0, 10, "")
        write_run(root, "j4", 0, 10, "")
        assert trial.main(["report", "--dir", str(root), "--repeat", "1"]) == 1
        assert "## Repeat 1:" in summary.read_text()

    def test_report_exits_0_for_a_run_that_passed(self, root, monkeypatch):
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        for stem in ("serial", "j2", "j4"):
            write_run(root, stem, 0, 10, "")
        assert trial.main(["report", "--dir", str(root), "--repeat", "1"]) == 0

    def test_plan_refuses_a_bad_repeat_count(self, monkeypatch, capsys):
        monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
        assert trial.main(["plan", "--roles", "apt", "--repeats", "9"]) == 1
        assert "from 1 to 5" in capsys.readouterr().err
