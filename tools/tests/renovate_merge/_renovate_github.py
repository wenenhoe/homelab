"""The stand-in for the pull requests the renovate_merge tests run against."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from _bodies import PLAIN_NOTES, body


@dataclass
class FakeGitHub:
    state_file: Path

    def state(self) -> dict:
        return json.loads(self.state_file.read_text())

    def save(self, state: dict) -> None:
        self.state_file.write_text(json.dumps(state))

    def add_pull(
        self,
        title: str = "chore(deps): update dependency example/tool to v1.4.3",
        description: str | None = None,
        branch: str | None = None,
        sha: str | None = None,
        base: str = "maintenance",
        login: str = "app/example-renovate",
        fork: bool = False,
        state_name: str = "OPEN",
        checks: list[list[list[str]]] | None = None,
        files: list[str] | None = None,
        diff: str = "",
        diff_error: str = "",
        labels: list[str] | None = None,
        auto_merge: bool = False,
    ) -> int:
        """Open a pull request in the fake and return its number. Its checks default to every required check passing."""
        state = self.state()
        number = len(state["prs"]) + 1
        listed = {
            "number": number,
            "title": title,
            "url": f"https://example.test/pull/{number}",
            "body": description if description is not None else body("example/tool", "1.4.2", "1.4.3", PLAIN_NOTES),
            "headRefName": branch or f"renovate/tool-{number}",
            "headRefOid": sha or f"{number:07d}" + "a" * 33,
            "baseRefName": base,
            "isCrossRepository": fork,
            "author": {"login": login, "is_bot": True},
            "labels": [{"name": name} for name in labels or []],
            "autoMergeRequest": {"mergeMethod": "MERGE"} if auto_merge else None,
        }
        passing = [[name, "pass"] for name in state["required"]]
        state["prs"].append(
            {"state": state_name, "listed": listed, "checks": checks or [passing], "files": files or [], "diff": diff, "diff_error": diff_error}
        )
        self.save(state)
        return number

    def merged(self) -> list[int]:
        return self.state()["merges"]

    def created(self) -> list[dict]:
        return self.state().get("created", [])

    def calls(self) -> list[list[str]]:
        return self.state()["calls"]
