"""The audit of the maintainer's laptop, run from WSL2.

    python3 -m workstation_audit [--windows-profile DIR] [--wsl-home DIR]
                                 [--push-credential PATH]... [--coding-agent-key PATH]...

Run from `tools/` in the clone. It walks the Windows profile and the WSL2 home and lists every credential-shaped path. The laptop may hold
the operator-host key handles (`.ssh/operator_a`, `.ssh/operator_b`, each a hardware-backed key's handle), the push credential and the
coding-agent host key; the last two are named with `--push-credential` and `--coding-agent-key`, each a path relative to the profile or the
home (repeatable). Anything else listed fails the audit.
Exit status: 0 nothing beyond those, 1 something beyond them, 2 the audit could not look (no Windows profile, or a tree with no files).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from workstation_audit.credentials import Scan, Verdict, allowances, judge, scan_tree
from workstation_audit.windows import CommandFailed, Runner, run_command, windows_profile

OK, FOUND, COULD_NOT_LOOK = 0, 1, 2


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="workstation_audit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--windows-profile", type=Path, help="the Windows user profile as a path in WSL2; found from %%USERPROFILE%% when not given")
    parser.add_argument("--wsl-home", type=Path, default=Path.home(), help="the WSL2 home directory (default: this user's)")
    parser.add_argument(
        "--push-credential", action="append", default=[], metavar="PATH", help="the push credential's file, relative to the profile or the home"
    )
    parser.add_argument(
        "--coding-agent-key", action="append", default=[], metavar="PATH", help="the coding-agent host key's file, relative to the profile or the home"
    )
    return parser.parse_args(argv)


def credential_lines(label: str, scan: Scan, verdict: Verdict) -> list[str]:
    lines = [f"{label}: {scan.root} ({scan.files} files looked at)"]
    lines += [f"  ok    {item.path}  {item.kind}, allowed as the {why}" for item, why in verdict.allowed]
    lines += [f"  FAIL  {item.path}  {item.kind}" for item in verdict.violations]
    lines += [f"  note  could not list {path}" for path in scan.unreadable]
    return lines


def main(argv: Sequence[str] | None = None, run: Runner = run_command) -> int:
    args = parse_args(argv)
    try:
        profile = args.windows_profile or windows_profile(run)
    except CommandFailed as error:
        print(f"cannot find the Windows profile ({error}); run this in WSL2, or give --windows-profile", file=sys.stderr)
        return COULD_NOT_LOOK
    permitted = allowances(tuple(args.push_credential), tuple(args.coding_agent_key))
    report: list[str] = []
    failures = 0
    empty: list[Path] = []
    for label, root, case_insensitive in (("windows", profile, True), ("wsl", args.wsl_home, False)):
        scan = scan_tree(root)
        verdict = judge(scan, permitted, case_insensitive)
        report += credential_lines(label, scan, verdict)
        failures += len(verdict.violations)
        if scan.files == 0:
            empty.append(root)
    print("\n".join(report))
    if empty:
        print(f"nothing to look at under {', '.join(map(str, empty))}: the audit proves nothing there", file=sys.stderr)
        return COULD_NOT_LOOK
    print("audit failed: credential-shaped paths beyond the three allowed" if failures else "audit passed")
    return FOUND if failures else OK


if __name__ == "__main__":
    raise SystemExit(main())
