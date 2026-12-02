"""python3 -m deliver_series.hooks [--base BRANCH] [--repo DIR] [-- PRE-COMMIT-ARGS...]

Run `pre-commit` over every file the checkout changes from `origin/<base>`, staged or not, new files included, with the hooks this
machine cannot run skipped: the same probes a delivery makes, so a session with a Docker daemon runs the hooks that need one and a
session without skips them. The skipped hooks are named once, with why, and `pre-commit` runs again while a hook that rewrote a file
leaves the tree changed, up to three runs. Anything after `--` replaces the default `run --files ...`.
Runs only where CLAUDE_CODE_REMOTE is `true`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from land_series.run import checked

from deliver_series.handover import skipped_by_reason
from deliver_series.needs import Probe, skipped
from deliver_series.probes import real
from deliver_series.repo import RepoError, fetch_base, toplevel
from deliver_series.repository import HOMELAB

MAX_RUNS = 3


def changed_files(checkout: Path, ref: str) -> list[str]:
    """Files that differ from `ref` in the tree, and those not tracked yet; a deleted file has nothing to check."""
    tracked = checked(["git", "-C", str(checkout), "diff", "--name-only", "--diff-filter=d", "-z", ref]).stdout
    untracked = checked(["git", "-C", str(checkout), "ls-files", "--others", "--exclude-standard", "-z"]).stdout
    return sorted({name.decode("utf-8", errors="surrogateescape") for name in (tracked + b"\0" + untracked).split(b"\0") if name})


def pre_commit_command() -> list[str]:
    if shutil.which("pre-commit"):
        return ["pre-commit"]
    if shutil.which("uvx"):
        return ["uvx", "--python", HOMELAB.python, "pre-commit"]
    raise RepoError("neither `pre-commit` nor `uvx` is on PATH, so the hooks cannot run")


def tree_state(checkout: Path, ref: str) -> dict[str, bytes]:
    """What each changed file holds, so a hook that rewrote a file, new or tracked, shows as a different state."""
    return {name: (checkout / name).read_bytes() for name in changed_files(checkout, ref) if (checkout / name).is_file()}


def run_hooks(checkout: Path, base: str, extra: Sequence[str], probes: Mapping[str, Probe] | None = None) -> int:
    ref = fetch_base(checkout, base)
    skips = skipped(probes or real(checkout / HOMELAB.ansible_dir))
    for reason, names in skipped_by_reason(skips).items():
        print(f"skipping {', '.join(names)}: {reason}", file=sys.stderr)
    env = {**os.environ, "SKIP": ",".join(skips)}  # a SKIP already set is ignored, as a delivery ignores it
    command = pre_commit_command()
    status = 0
    for attempt in range(1, MAX_RUNS + 1):
        files = changed_files(checkout, ref)
        arguments = list(extra) or (["run", "--files", *files] if files else [])
        if not arguments:
            print("nothing changed from the base, so there is nothing to check", file=sys.stderr)
            return 0
        before = tree_state(checkout, ref)
        status = subprocess.run([*command, *arguments], cwd=checkout, env=env, check=False).returncode
        if status == 0 or tree_state(checkout, ref) == before:
            return status
        if attempt < MAX_RUNS:
            print("a hook changed files; running again", file=sys.stderr)
    return status


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    extra: list[str] = []
    if "--" in arguments:
        cut = arguments.index("--")
        arguments, extra = arguments[:cut], arguments[cut + 1 :]
    parser = argparse.ArgumentParser(prog="deliver_series.hooks", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=HOMELAB.default_base, help=f"the branch the series lands on (default: {HOMELAB.default_base})")
    parser.add_argument("--repo", type=Path, default=Path(), help="the checkout (default: the one the current directory is in)")
    args = parser.parse_args(arguments)
    variable, value = HOMELAB.session_variable
    if os.environ.get(variable) != value:
        print(f"deliver_series.hooks: this runs only where {variable} is `{value}`", file=sys.stderr)
        return 1
    try:
        return run_hooks(toplevel(args.repo), args.base, extra)
    except RepoError as error:
        print(f"deliver_series.hooks: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
