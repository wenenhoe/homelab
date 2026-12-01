"""The stand-in for the remote and the `gh` the land_series tests run against."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from _series_repo import git


@dataclass
class FakeGitHub:
    """The remote `origin` (a bare repository) and the `gh` on PATH that merges into it."""

    remote: Path
    state_file: Path

    def state(self) -> dict:
        return json.loads(self.state_file.read_text())

    def calls(self, *verb: str) -> list[list[str]]:
        return [call for call in self.state()["calls"] if call[: len(verb)] == list(verb)]

    def branches(self) -> list[str]:
        return git(self.remote, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()

    def merges_on(self, branch: str) -> list[str]:
        return git(self.remote, "log", "--first-parent", "--merges", "--format=%s", branch).splitlines()

    def merges_on_main(self) -> list[str]:
        return self.merges_on("main")

    def file_on_main(self, name: str) -> str:
        return git(self.remote, "show", f"main:{name}")
