"""Asking Windows and this WSL2 distribution what they hold: the command runner, the Windows profile and the installed software."""

from __future__ import annotations

import re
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


UNINSTALL_KEYS = (
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
)
DISPLAY_NAME = re.compile(r"^\s+DisplayName\s+REG_SZ\s+(.+?)\s*$")
STORE_PACKAGES = "Get-AppxPackage | ForEach-Object { $_.Name }"


def installed_programs(run: Runner) -> list[str]:
    """The display name of every installed Windows program, for the machine and for this user, and the name of every Store package.

    Every source must answer: one that fails raises CommandFailed, so a list that is short because a probe broke is never read as clean.
    """
    names: list[str] = []
    for key in UNINSTALL_KEYS:
        names += [match.group(1) for line in run(["reg.exe", "query", key, "/s", "/v", "DisplayName"]).splitlines() if (match := DISPLAY_NAME.match(line))]
    names += [line.strip() for line in run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", STORE_PACKAGES]).splitlines() if line.strip()]
    return names


def installed_packages(run: Runner) -> list[str]:
    """The name of every Debian package installed in this WSL2 distribution."""
    return [line.strip() for line in run(["dpkg-query", "-W", "-f=${Package}\\n"]).splitlines() if line.strip()]
