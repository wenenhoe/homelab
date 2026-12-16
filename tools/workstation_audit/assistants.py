"""Desktop assistants and agents with local tool access, and finding which of them the laptop has.

The list below is the repo's record of what ADR 0056 means by "software that handles untrusted content with local tool access". An entry
names every way the audit can tell the software is there; adding a product is adding an entry. Standard library only.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Assistant:
    """One product and the traces that show it is on the laptop.

    The `*_programs` and `*_packages` patterns are shell-style and match whole names, case-insensitively; paths are relative to the
    Windows profile or the WSL2 home.
    """

    name: str
    windows_programs: tuple[str, ...] = ()
    windows_paths: tuple[str, ...] = ()
    linux_packages: tuple[str, ...] = ()
    linux_commands: tuple[str, ...] = ()
    linux_paths: tuple[str, ...] = ()


ASSISTANTS = (
    Assistant(
        "Claude Desktop",
        windows_programs=("Claude", "AnthropicPBC.Claude"),
        windows_paths=("AppData/Local/AnthropicClaude", "AppData/Roaming/Claude"),
        linux_packages=("claude-desktop",),
    ),
    Assistant(
        "Claude Code",
        windows_paths=(".claude", "AppData/Local/Programs/claude"),
        linux_packages=("claude-code",),
        linux_commands=("claude",),
        linux_paths=(".claude",),
    ),
    Assistant("ChatGPT Desktop", windows_programs=("ChatGPT", "OpenAI.ChatGPT-Desktop"), linux_packages=("chatgpt-desktop",)),
    Assistant("Codex", windows_programs=("Codex", "OpenAI.Codex"), windows_paths=(".codex",), linux_commands=("codex",), linux_paths=(".codex",)),
    Assistant("Gemini CLI", windows_paths=(".gemini",), linux_commands=("gemini",), linux_paths=(".gemini",)),
    Assistant(
        "Cursor",
        windows_programs=("Cursor*",),
        windows_paths=("AppData/Local/Programs/cursor", ".cursor"),
        linux_commands=("cursor",),
        linux_paths=(".cursor",),
    ),
    Assistant(
        "Windsurf",
        windows_programs=("Windsurf*",),
        windows_paths=("AppData/Local/Programs/Windsurf",),
        linux_commands=("windsurf",),
        linux_paths=(".windsurf",),
    ),
    Assistant("Goose", windows_programs=("Goose",), linux_packages=("goose",), linux_commands=("goose",), linux_paths=(".config/goose",)),
)
# Where a tool installed for one user puts its command, besides the directories of PATH.
USER_COMMAND_DIRECTORIES = (".local/bin", ".npm-global/bin", ".bun/bin", ".cargo/bin", ".claude/local")


@dataclass(frozen=True)
class Present:
    """An assistant found on the laptop, where, and what showed it."""

    name: str
    where: str
    evidence: str


def _matches(patterns: Sequence[str], names: Sequence[str]) -> str | None:
    for name in names:
        if any(fnmatch.fnmatchcase(name.casefold(), pattern.casefold()) for pattern in patterns):
            return name
    return None


def find_on_windows(profile: Path, programs: Sequence[str], assistants: Sequence[Assistant] = ASSISTANTS) -> list[Present]:
    """The assistants present in Windows: named by an installed program or Store package in `programs`, or with a directory under the profile."""
    found: list[Present] = []
    for assistant in assistants:
        if (name := _matches(assistant.windows_programs, programs)) is not None:
            found.append(Present(assistant.name, "windows", f'installed as "{name}"'))
        found += [Present(assistant.name, "windows", f"{relative} exists") for relative in assistant.windows_paths if (profile / relative).exists()]
    return found


def find_in_wsl(home: Path, packages: Sequence[str], path_directories: Sequence[Path], assistants: Sequence[Assistant] = ASSISTANTS) -> list[Present]:
    """The assistants present in WSL2: a package in `packages`, a command in a directory of PATH or a user's command directory, or a path under the home."""
    directories = [*path_directories, *(home / relative for relative in USER_COMMAND_DIRECTORIES)]
    found: list[Present] = []
    for assistant in assistants:
        if (name := _matches(assistant.linux_packages, packages)) is not None:
            found.append(Present(assistant.name, "wsl", f'package "{name}" is installed'))
        for command in assistant.linux_commands:
            if (location := next((directory for directory in directories if (directory / command).is_file()), None)) is not None:
                found.append(Present(assistant.name, "wsl", f"command {location / command}"))
        found += [Present(assistant.name, "wsl", f"{relative} exists") for relative in assistant.linux_paths if (home / relative).exists()]
    return found


def path_directories(path: str) -> list[Path]:
    """The directories of a PATH value, with the empty entries a trailing colon leaves left out."""
    return [Path(entry) for entry in path.split(os.pathsep) if entry]
