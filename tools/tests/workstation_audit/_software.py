"""A stand-in for what `reg.exe`, `powershell.exe` and `dpkg-query` print, for the audit's tests."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from workstation_audit.windows import UNINSTALL_KEYS, CommandFailed

HKCU = UNINSTALL_KEYS[2]


def reg_output(names: Sequence[str]) -> str:
    """What `reg.exe query KEY /s /v DisplayName` prints for entries with these display names."""
    entries = "".join(
        f"\nHKEY_CURRENT_USER\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\app{index}\n    DisplayName    REG_SZ    {name}\n"
        for index, name in enumerate(names)
    )
    return f"{entries}\nEnd of search: {len(names)} match(es) found.\n"


class FakeSoftware:
    """Answers each command the audit runs.

    `programs` is the installed programs by registry key (the current user's when a list), `failing` the programs whose command fails.
    """

    def __init__(
        self,
        programs: Mapping[str, Sequence[str]] | Sequence[str] = (),
        store: Sequence[str] = (),
        packages: Sequence[str] = ("bash", "coreutils"),
        failing: Sequence[str] = (),
    ):
        self.programs = programs if isinstance(programs, Mapping) else {HKCU: list(programs)}
        self.store = store
        self.packages = packages
        self.failing = failing
        self.asked: list[list[str]] = []

    def __call__(self, argv: Sequence[str]) -> str:
        self.asked.append(list(argv))
        if argv[0] in self.failing:
            raise CommandFailed(f"{argv[0]} exited 1: failed")
        if argv[0] == "reg.exe":
            return reg_output(self.programs.get(argv[2], []))
        if argv[0] == "powershell.exe":
            return "".join(f"{name}\r\n" for name in self.store)
        if argv[0] == "dpkg-query":
            return "".join(f"{name}\n" for name in self.packages)
        raise CommandFailed(f"unexpected {argv}")
