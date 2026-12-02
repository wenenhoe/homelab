"""The checks a repository says a pull request needs, from a manifest in the repository, for one whose rulesets GitHub does not serve.

`.github/required-checks.yml` on the base branch lists each check by the name `gh pr checks` prints. A check with no `paths` is needed
on every pull request. A check with `paths` is needed only when the pull request changes a file matching one of them: a workflow
filtered by `on.pull_request.paths` posts no check at all on any other pull request, so a fixed list would wait for it until the time
limit. The file is read from `origin/<base>`, not from the working tree or the pull request, so a pull request cannot change what it is
held to. A path pattern is matched as `PurePosixPath.full_match` does, which agrees with GitHub's filter for `*`, `**`, `?` and `[]`; a
pattern GitHub reads differently (a leading `!`) is refused.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import yaml
from land_series.run import CommandError, run

from renovate_merge import gh

MANIFEST = ".github/required-checks.yml"
REMOTE = "origin"
FETCH_TIMEOUT_SECONDS = 120.0


class ManifestError(Exception):
    """The manifest exists but cannot be used."""


@dataclass(frozen=True)
class Check:
    name: str
    paths: tuple[str, ...] = ()

    def needed(self, files: Sequence[str]) -> bool:
        return not self.paths or any(PurePosixPath(file).full_match(pattern) for file in files for pattern in self.paths)


def parse(text: str) -> tuple[Check, ...]:
    try:
        record = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ManifestError(f"{MANIFEST} is not YAML: {error}") from error
    if not isinstance(record, dict) or set(record) != {"checks"} or not isinstance(record["checks"], list) or not record["checks"]:
        raise ManifestError(f"{MANIFEST} must be a mapping with one key, `checks`, holding a list of at least one check")
    checks: list[Check] = []
    for item in record["checks"]:
        if not isinstance(item, dict) or not set(item) <= {"name", "paths"} or not isinstance(item.get("name"), str) or not item["name"].strip():
            raise ManifestError(f"{MANIFEST}: each check is a mapping with a `name` and optionally `paths`, not {item!r}")
        paths = item.get("paths", [])
        if not isinstance(paths, list) or not all(isinstance(path, str) and path and not path.startswith("!") for path in paths):
            raise ManifestError(f"{MANIFEST}: `paths` of {item['name']!r} must be a list of patterns, none empty or starting with `!`")
        checks.append(Check(item["name"], tuple(paths)))
    names = [check.name for check in checks]
    if len(set(names)) != len(names):
        raise ManifestError(f"{MANIFEST} names a check twice: {', '.join(sorted({name for name in names if names.count(name) > 1}))}")
    return tuple(checks)


def load(repo: Path, base: str, progress: Callable[[str], None] = lambda _: None) -> tuple[Check, ...] | None:
    """The manifest on `origin/<base>`, or None when that branch has none. The branch is fetched first; when that fails the copy already held is read."""
    ref = f"{REMOTE}/{base}"
    try:
        fetched = run(["git", "-C", str(repo), "fetch", "--quiet", REMOTE, base], timeout=FETCH_TIMEOUT_SECONDS)
    except CommandError as error:
        fetched, detail = None, str(error)
    else:
        detail = fetched.output
    if fetched is None or fetched.returncode != 0:
        progress(f"renovate_merge: could not fetch {ref}, reading the copy already held: {' '.join(detail.split())}")
    try:
        shown = run(["git", "-C", str(repo), "show", f"{ref}:{MANIFEST}"])
    except CommandError as error:
        raise ManifestError(f"cannot read {MANIFEST} on {ref}: {error}") from error
    if shown.returncode != 0:
        return None
    return parse(shown.stdout.decode("utf-8", errors="replace"))


def changed_files(repo: Path, number: int, sleep: Callable[[float], None] = time.sleep) -> list[str]:
    """Every path the pull request changes, a renamed file under its old name too, since a path filter matches either."""
    out = gh.read(
        repo, "api", f"repos/{{owner}}/{{repo}}/pulls/{number}/files", "--paginate", "--jq", ".[] | .filename, (.previous_filename // empty)", sleep=sleep
    )
    return [line for line in out.splitlines() if line]


def required_for(checks: Sequence[Check], files: Sequence[str]) -> frozenset[str]:
    return frozenset(check.name for check in checks if check.needed(files))
