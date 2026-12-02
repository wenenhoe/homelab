"""The part of a failed CI job's log worth reading: what failed, without the setup and the checkout cleanup around it.

A job's log is thousands of lines, and its last hundred are the runner removing credentials. The tools that fail a job each print their
verdict in a shape of their own, so each shape is recognised and cut to its verdict; a log of no known shape is cut to the output of the
step that failed, which is what follows the last `##[endgroup]` before the first `##[error]`.

The input is what `gh api repos/{owner}/{repo}/actions/jobs/<id>/logs` prints (a timestamp and the text on each line) or what
`gh run view --log-failed` prints (a job and a step name before the timestamp); both are read, as are lines with colour codes.
"""

from __future__ import annotations

import re
from collections.abc import Callable

MAX_LINES = 40
MAX_WIDTH = 200
MAX_LINES_PER_FAILURE = 14

_COLOUR = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# `gh run view --log-failed` puts the job and the step before the timestamp; a tab inside the text is not mistaken for them.
_COLUMNS = re.compile(r"^[^\t]*\t[^\t]*\t(?=\d{4}-\d{2}-\d{2}T)")
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?")
# The runner's own lines, which every job prints and none of which says why it failed.
_NOISE = re.compile(
    r"^(\[command\]|##\[(start|end)-action|Post job cleanup\.|Cleaning up orphan processes|git version |"
    r"Temporarily overriding HOME=|Adding repository directory to the temporary|"
    r"Removing (SSH command configuration|HTTP extra header|includeIf entries|credentials config))"
)
_GROUP = re.compile(r"^##\[(group|endgroup)\]")
_ERROR = re.compile(r"^##\[error\]")
_GENERIC_ERROR = re.compile(r"^Process completed with exit code \d+\.?$")


def excerpt(log: str) -> list[str]:
    """The lines of `log` that say why the job failed: at most `MAX_LINES`, none wider than `MAX_WIDTH`."""
    lines = _normalise(log)
    for extract in _EXTRACTORS:
        found = extract(lines)
        if found:
            return _finish(found + _messages(lines, found))
    return _finish(_failed_step(lines))


def _normalise(log: str) -> list[str]:
    """One string per line without colour codes, runner columns, timestamp or trailing space; blank lines and the runner's own lines are dropped."""
    lines = []
    for raw in log.splitlines():
        line = _TIMESTAMP.sub("", _COLUMNS.sub("", _COLOUR.sub("", raw))).rstrip()
        if line.strip() and not _NOISE.match(line):
            lines.append(line)
    return lines


def _finish(lines: list[str]) -> list[str]:
    """Without the group markers, `##[error]` shown as the message it holds, each line cut to a width, and only the last `MAX_LINES` of a long excerpt."""
    shown = [_ERROR.sub("", line) if _ERROR.match(line) else line for line in lines if not _GROUP.match(line)]
    shown = [line if len(line) <= MAX_WIDTH else line[: MAX_WIDTH - 1] + "…" for line in shown]
    return shown[-MAX_LINES:]


def _messages(lines: list[str], found: list[str]) -> list[str]:
    """The `##[error]` lines that say more than the exit code, when the excerpt does not already hold them."""
    return [line for line in lines if _ERROR.match(line) and line not in found and not _GENERIC_ERROR.match(_ERROR.sub("", line))]


def _failed_step(lines: list[str]) -> list[str]:
    """The output of the step that failed: from the last `##[endgroup]` before the first `##[error]` through the error lines."""
    first = next((index for index, line in enumerate(lines) if _ERROR.match(line)), None)
    if first is None:
        return lines[-MAX_LINES // 2 :]
    start = next((index + 1 for index in range(first - 1, -1, -1) if lines[index].startswith("##[endgroup]")), max(first - MAX_LINES // 2, 0))
    errors = [line for line in lines[first:] if _ERROR.match(line)]
    informative = [line for line in errors if not _GENERIC_ERROR.match(_ERROR.sub("", line))]
    return lines[start:first] + (informative or errors[:1])


def _after(lines: list[str], start: int, stop: Callable[[str], bool], limit: int = MAX_LINES_PER_FAILURE) -> list[str]:
    """`lines[start]` and what follows it until `stop` says a line begins the next thing, or `limit` lines have been taken."""
    taken = [lines[start]]
    for line in lines[start + 1 :]:
        if stop(line) or len(taken) >= limit:
            break
        taken.append(line)
    return taken


def _bats(lines: list[str]) -> list[str]:
    """Each `not ok` test with the `#` lines Bats prints under it."""
    found: list[str] = []
    for index, line in enumerate(lines):
        if re.match(r"not ok \d+ ", line):
            found += _after(lines, index, lambda next_line: next_line != "#" and not next_line.startswith("# "))
    return found


def _pytest(lines: list[str]) -> list[str]:
    """The assertion lines pytest printed, then its short summary and the count line that ends it."""
    start = next((index for index, line in enumerate(lines) if "short test summary info" in line), None)
    if start is None:
        return []
    asserted = [line for line in lines[:start] if re.match(r"E {3}", line)][-MAX_LINES_PER_FAILURE:]
    summary = _after(lines, start, lambda line: bool(re.match(r"=+ .* =+$", line)) and "short test summary" not in line, MAX_LINES)
    closing = next((line for line in lines[start:] if re.match(r"=+ .*(failed|error).* =+$", line)), None)
    return asserted + summary + ([closing] if closing else [])


def _pre_commit(lines: list[str]) -> list[str]:
    """Each hook that printed `Failed`, with its output up to the next hook's line."""
    hook = re.compile(r".+\.{3,}(Passed|Failed|Skipped)$")
    found: list[str] = []
    for index, line in enumerate(lines):
        if re.match(r".+\.{3,}Failed$", line):
            found += _after(lines, index, lambda next_line: bool(hook.match(next_line)) or next_line.startswith("##["))
    return found


def _docker_build(lines: list[str]) -> list[str]:
    """BuildKit's first failed step, through the `ERROR: failed to build` line that follows its Dockerfile excerpt."""
    start = next((index for index, line in enumerate(lines) if re.match(r"#\d+ ERROR:", line)), None)
    if start is None:
        return []
    return _after(lines, start, lambda line: line.startswith("##["), MAX_LINES)


def _molecule(lines: list[str]) -> list[str]:
    """The scenario actions that failed, the first Ansible `fatal`, and the rows and line of the summary that name the failed role."""
    patterns = (r".*Executed: Failed", r"fatal: .*FAILED!", r"\| .* \| FAILED \|", r"FAILED: \S+$")
    return [line for line in lines if any(re.match(pattern, line) for pattern in patterns)]


_EXTRACTORS: tuple[Callable[[list[str]], list[str]], ...] = (_bats, _pytest, _pre_commit, _docker_build, _molecule)
