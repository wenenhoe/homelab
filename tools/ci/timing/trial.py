"""Plans and reports the on-demand trial of `molecule-test-all.sh -j` on a runner.

The workflow runs one set of roles three ways on one runner (serial, `-j 2`,
`-j 4`), so the runner's own noise is the same in all three. It writes, per
mode, the script's log and the table the script appends to its job summary,
and one `modes.tsv` row per mode: mode, exit status and wall seconds.
Nothing here reads or writes the timings the shard table is balanced on.

Usage (from tools/):
  python -m ci.timing.trial plan --roles "apt docker" --repeats 3
  python -m ci.timing.trial report --dir DIR --repeat N
`plan` writes roles=<names, space-separated> and repeats=<json array> to
$GITHUB_OUTPUT (stdout if unset). `report` appends to $GITHUB_STEP_SUMMARY and
exits 1 when any mode failed or left no result.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from ci.output import write_output, write_summary_markdown
from ci.scope.molecule_scope import REPO_ROOT

# (file stem, label) in the order the workflow runs them; the first is the baseline.
MODES = (("serial", "serial"), ("j2", "-j 2"), ("j4", "-j 4"))
MAX_REPEATS = 5
MAX_FAILURE_LINES = 5
MAX_LINE_LENGTH = 300

ROLE_NAME = re.compile(r"^[A-Za-z0-9_]+$")
TABLE_ROW = re.compile(r"^\| (?P<role>[^|\s]+) \| (?P<scenario>[^|\s]+) \| (?P<seconds>\d+) \| (?P<result>\S+) \|$")
SECTION = re.compile(r"^--- (?P<name>.+?)(?: \((?:passed|FAILED)\))? ---$")
# What Ansible and Molecule print when a task or the run fails. "ERROR" alone
# would also match tasks that ignore their errors, which print it in lower case.
FAILURE_LINE = re.compile(r"fatal:|FAILED!|CRITICAL|ERROR|Traceback")


class TrialError(Exception):
    """An input the trial cannot run with."""


def parse_roles(text: str, repo_root: Path = REPO_ROOT) -> list[str]:
    """The roles named, each one with Molecule scenarios and none repeated."""
    roles = text.split()
    if not roles:
        raise TrialError("name at least one role")
    for role in roles:
        if not ROLE_NAME.match(role):
            raise TrialError(f"{role!r} is not a role name")
        if not any((repo_root / "ansible/roles" / role / "molecule").glob("*/molecule.yml")):
            raise TrialError(f"role {role} has no Molecule scenario")
    if len(set(roles)) != len(roles):
        raise TrialError("a role is named twice")
    return roles


def parse_repeats(text: str) -> int:
    if not re.fullmatch(r"[0-9]+", text.strip()) or not 1 <= int(text) <= MAX_REPEATS:
        raise TrialError(f"repeats is a whole number from 1 to {MAX_REPEATS}")
    return int(text)


def parse_table(text: str) -> list[tuple[str, str, int, str]]:
    """The (role, scenario, seconds, result) rows of the table `molecule-test-all.sh` prints."""
    rows = []
    for line in text.splitlines():
        match = TABLE_ROW.match(line)
        if match:
            rows.append((match["role"], match["scenario"], int(match["seconds"]), match["result"]))
    return rows


def failure_lines(log: str) -> list[tuple[str, str]]:
    """(section, line) for each failure message, at most MAX_FAILURE_LINES under one `--- role: scenario ---` heading.

    `-j` prints a scenario's whole output under its heading when it ends; a
    serial run prints the heading before the scenario starts. Both put a
    message under the scenario that produced it.
    """
    found: list[tuple[str, str]] = []
    section = ""
    counts: dict[str, int] = {}
    for line in log.splitlines():
        heading = SECTION.match(line)
        if heading:
            section = heading["name"]
        elif FAILURE_LINE.search(line) and counts.get(section, 0) < MAX_FAILURE_LINES:
            counts[section] = counts.get(section, 0) + 1
            found.append((section, line.strip()[:MAX_LINE_LENGTH]))
    return found


def read_modes(directory: Path) -> dict[str, tuple[int, int]]:
    """Mode stem -> (exit status, wall seconds), for each mode that recorded one."""
    modes: dict[str, tuple[int, int]] = {}
    path = directory / "modes.tsv"
    if not path.is_file():
        return modes
    for line in path.read_text().splitlines():
        stem, status, seconds = line.split("\t")
        modes[stem] = (int(status), int(seconds))
    return modes


def _read(path: Path) -> str:
    return path.read_text(errors="replace") if path.is_file() else ""


def render(directory: Path, repeat: int, runner: str) -> tuple[str, bool]:
    """The job summary for one runner's three runs, and whether every mode passed."""
    modes = read_modes(directory)
    rows = {stem: parse_table(_read(directory / f"{stem}.table")) for stem, _ in MODES}
    out = [
        f"## Repeat {repeat}: {runner}",
        "",
        "The three runs follow one another on this runner, serial first, so the serial run also pulls the images the other two find already there.",
        "",
        "| Mode | Wall time | Speedup | Scenarios run | Failed | Exit |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    ok = True
    baseline = modes.get(MODES[0][0], (0, 0))[1]
    for stem, label in MODES:
        if stem not in modes:
            out.append(f"| {label} | no result | | | | |")
            ok = False
            continue
        status, wall = modes[stem]
        failed = sum(1 for row in rows[stem] if row[3] != "passed")
        speedup = f"{baseline / wall:.2f}x" if baseline and wall and stem != MODES[0][0] else ""
        out.append(f"| {label} | {wall} s | {speedup} | {len(rows[stem])} | {failed} | {status} |")
        ok = ok and status == 0 and failed == 0

    # A scenario a failed role never started is in no table, and shows as a dash.
    scenarios = sorted({(role, scenario) for stem, _ in MODES for role, scenario, _, _ in rows[stem]})
    out += ["", "| Role | Scenario | " + " | ".join(label for _, label in MODES) + " |", "| :--- | :--- | " + " | ".join("---:" for _ in MODES) + " |"]
    for role, scenario in scenarios:
        cells = []
        for stem, _ in MODES:
            match = next((row for row in rows[stem] if row[:2] == (role, scenario)), None)
            cells.append("—" if match is None else f"{match[2]} s" + ("" if match[3] == "passed" else f" **{match[3]}**"))
        out.append(f"| {role} | {scenario} | " + " | ".join(cells) + " |")

    for stem, label in MODES:
        messages = failure_lines(_read(directory / f"{stem}.log")) if stem in modes and modes[stem][0] != 0 else []
        if messages:
            out += ["", f"<details><summary>Failure messages, {label}</summary>", "", "~~~~text"]
            out += [f"[{section or 'before any scenario'}] {line}" for section, line in messages]
            out += ["~~~~", "", "</details>"]
    return "\n".join(out) + "\n", ok


def runner_description() -> str:
    image = os.environ.get("ImageVersion")  # noqa: SIM112 - the name the runner image sets
    return f"{os.cpu_count()} CPUs" + (f", image {image}" if image else "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--roles", required=True)
    plan.add_argument("--repeats", required=True)
    report = sub.add_parser("report")
    report.add_argument("--dir", type=Path, required=True)
    report.add_argument("--repeat", type=int, required=True)
    args = parser.parse_args(argv)

    if args.command == "plan":
        try:
            roles = parse_roles(args.roles)
            repeats = parse_repeats(args.repeats)
        except TrialError as exc:
            print(f"::error::{exc}", file=sys.stderr)
            return 1
        write_output("roles", " ".join(roles))
        write_output("repeats", json.dumps(list(range(1, repeats + 1)), separators=(",", ":")))
        return 0

    text, ok = render(args.dir, args.repeat, runner_description())
    print(text)
    write_summary_markdown(text)
    if not ok:
        print("::error::a mode failed or left no result", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
