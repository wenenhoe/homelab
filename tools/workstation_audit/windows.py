"""Reaching Windows from WSL2: the command runner and the location of the Windows profile."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

COMMAND_TIMEOUT_SECONDS = 180
# `cmd.exe` and `powershell.exe` warn about, and some refuse, a working directory on the WSL2 file system.
WINDOWS_WORKING_DIRECTORY = Path("/mnt/c")


class CommandFailed(Exception):
    """A command did not run or exited non-zero; the message says which and why."""


Runner = Callable[[Sequence[str]], str]


def run_command(argv: Sequence[str]) -> str:
    """Run `argv` and return its standard output; raise CommandFailed on anything but a clean exit."""
    cwd = WINDOWS_WORKING_DIRECTORY if WINDOWS_WORKING_DIRECTORY.is_dir() else None
    try:
        result = subprocess.run(list(argv), capture_output=True, check=False, cwd=cwd, encoding="utf-8", errors="replace", timeout=COMMAND_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as error:
        raise CommandFailed(f"{argv[0]} did not run: {error}") from error
    if result.returncode != 0:
        raise CommandFailed(f"{argv[0]} exited {result.returncode}: {result.stderr.strip()}")
    return result.stdout


def windows_profile(run: Runner) -> Path:
    """The Windows user profile as a WSL2 path, from `%USERPROFILE%` and `wslpath`."""
    value = run(["cmd.exe", "/c", "echo %USERPROFILE%"]).strip()
    if not value or "%" in value:
        raise CommandFailed(f"cmd.exe gave no user profile: {value!r}")
    path = Path(run(["wslpath", "-u", value]).strip())
    if not path.is_dir():
        raise CommandFailed(f"the Windows profile {value} is not a directory at {path}")
    return path
