"""Ranks the slowest tasks in the log of a Molecule run that had `profile_tasks` on.

`ansible.posix.profile_tasks` ends each playbook with a TASKS RECAP block of
`<task name> ---- <seconds>s` lines. `molecule-test-all.sh` heads each
scenario's output with `--- <role>: <scenario> ...`, so the lines are
attributed to that scenario. A task that runs in several playbooks of a
scenario (a helper in prepare and again in converge) is summed.

Usage (from tools/): python -m ci.timing.profile LOG [--top N]
Prints a Markdown table and appends it to $GITHUB_STEP_SUMMARY when set.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

from ci.output import write_summary_markdown

DEFAULT_TOP = 30

ANSI = re.compile(r"\x1b\[[0-9;]*m")
SCENARIO = re.compile(r"^--- ([\w.-]+): ([\w.-]+)(?: \(\w+\))? ---$")
RECAP = re.compile(r"^TASKS RECAP \*+$")
TASK = re.compile(r"^(?P<name>.+?) -{3,} (?P<seconds>\d+(?:\.\d+)?)s$")
# Every other line in the block is a date line or a separator of `=`.
END_OF_BLOCK = re.compile(r"^(?:INFO|WARNING|ERROR|CRITICAL|PLAY RECAP|PLAY \[|TASK \[)\b")


def parse(text: str) -> dict[tuple[str, str], dict[str, float]]:
    """Seconds per task name, for each (role, scenario) the log names."""
    result: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    current: tuple[str, str] | None = None
    in_recap = False
    for raw in text.splitlines():
        line = ANSI.sub("", raw).rstrip()
        header = SCENARIO.match(line)
        if header:
            current = (header.group(1), header.group(2))
            in_recap = False
        elif RECAP.match(line):
            in_recap = True
        elif in_recap and END_OF_BLOCK.match(line):
            in_recap = False
        elif in_recap and current is not None:
            task = TASK.match(line)
            if task:
                result[current][task["name"]] += float(task["seconds"])
    return {key: dict(tasks) for key, tasks in result.items()}


def markdown(profile: dict[tuple[str, str], dict[str, float]], top: int) -> str:
    rows = sorted(
        ((seconds, role, scenario, name) for (role, scenario), tasks in profile.items() for name, seconds in tasks.items()),
        key=lambda row: (-row[0], row[1], row[2], row[3]),
    )
    if not rows:
        return "### Slowest tasks\n\nNo `profile_tasks` output in the log.\n"
    lines = [
        f"### Slowest tasks ({min(top, len(rows))} of {len(rows)})",
        "",
        "| Role | Scenario | Task | Seconds |",
        "| :--- | :--- | :--- | ---: |",
    ]
    for seconds, role, scenario, name in rows[:top]:
        lines.append(f"| {role} | {scenario} | {name.replace('|', '\\|')} | {seconds:.1f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("--top", type=int, default=DEFAULT_TOP)
    args = parser.parse_args(argv)
    text = markdown(parse(args.log.read_text(errors="replace")), args.top)
    print(text)
    write_summary_markdown(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
