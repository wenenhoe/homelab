"""The commands of five CI jobs, run on a checkout, or a line saying what this machine lacks to run them.

The replay runs these once at a pull request's last commit, when CI would start the job (`TipCheck`), so a failure CI would find shows
before a push. A job that needs what the machine does not have (a browser, a credential, the network) prints `unavailable: <what>` and
exits with `UNAVAILABLE`, which the replay reports as not run and the delivery's handover lists; it never counts as a pass.

Usage (from tools/): python -m land_series.jobs {shell-tests,doc-site,mermaid-check,release-checksums,secret-scan} [--base REV]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ci.scan import gitleaks_range

from land_series.replay import UNAVAILABLE

REPO_ROOT = Path(__file__).resolve().parents[2]
CHROME_COMMANDS = ("google-chrome", "google-chrome-stable", "chrome")
CHROME_PATH = Path("/opt/google/chrome/chrome")
# `doc_scripts.check_mermaid` exits with this when Docker could not run the renderer, so no block was judged.
MERMAID_NO_VERDICT = 2

# Runs `argv` in `cwd` with the output going straight to ours, and returns the exit status; `env` replaces the environment when given.
Runner = Callable[[Sequence[str], Path, Mapping[str, str] | None], int]
# Runs `argv` in `cwd` and returns what it printed to stdout, raising `OSError` or `subprocess.CalledProcessError` when it cannot.
Capture = Callable[[Sequence[str], Path], str]


class Unavailable(Exception):
    """The machine lacks something the job needs."""


def stream(argv: Sequence[str], cwd: Path, env: Mapping[str, str] | None = None) -> int:
    try:
        return subprocess.run(list(argv), cwd=cwd, env=None if env is None else dict(env), stdin=subprocess.DEVNULL, check=False).returncode
    except OSError as error:
        raise Unavailable(f"`{argv[0]}` cannot be run: {error}") from error


def capture(argv: Sequence[str], cwd: Path) -> str:
    return subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL).stdout


@dataclass(frozen=True)
class Context:
    root: Path
    base: str
    run: Runner = stream
    capture: Capture = capture
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)
    which: Callable[[str], str | None] = shutil.which
    chrome: Path = CHROME_PATH
    cpus: int = field(default_factory=lambda: os.cpu_count() or 1)

    @property
    def tools(self) -> Path:
        return self.root / "tools"

    def module(self, name: str, *args: str) -> list[str]:
        return [sys.executable, "-m", name, *args]


def first_failure(*codes: int) -> int:
    return next((code for code in codes if code), 0)


def shell_tests(ctx: Context) -> int:
    """The Bats suite on the pinned clones, kept in the user's cache so they are fetched once; one file per core where `parallel` is installed."""
    if not any((ctx.root / "tools/tests/shell").rglob("*.bats")):
        print("tools/tests/shell holds no .bats file, so there is no suite to run")
        return 0
    cache = Path(ctx.env.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "homelab" / "bats"
    if ctx.run(ctx.module("ci.shell_tests.fetch", str(cache)), ctx.tools, None) != 0:
        raise Unavailable("the pinned Bats clones could not be fetched, which takes git and GitHub")
    # CI runs the files side by side, which `--jobs` can only do with GNU `parallel`; without it the run is serial, as before.
    side_by_side = ["--jobs", str(ctx.cpus), "--no-parallelize-within-files"] if ctx.which("parallel") else []
    return ctx.run(
        ["env", f"BATS_LIB_PATH={cache}", str(cache / "bats-core/bin/bats"), *side_by_side, "--print-output-on-failure", "tools/tests/shell"], ctx.root, None
    )


def doc_site(ctx: Context) -> int:
    """Build the site and check the layout of a sample of pages and of the changed documents at phone widths, as CI does."""
    if not (ctx.chrome.exists() or any(ctx.which(command) for command in CHROME_COMMANDS)):
        raise Unavailable("Google Chrome is not installed, which the layout check starts")
    try:
        head = ctx.capture(["git", "rev-parse", "HEAD"], ctx.root).strip()
        changed = ctx.capture(["git", "diff", "--name-only", ctx.base, "HEAD"], ctx.root)
    except (OSError, subprocess.CalledProcessError) as error:
        raise Unavailable(f"git cannot list what the pull request changes: {error}") from error
    with tempfile.TemporaryDirectory(prefix="doc-site-") as scratch:
        site, listing = Path(scratch) / "site", Path(scratch) / "changed.txt"
        listing.write_text(changed)
        built = ctx.run(ctx.module("doc_site", "--commit", head, "--out", str(site)), ctx.tools, None)
        if built != 0:
            return built
        return ctx.run(ctx.module("doc_site.layout", "--sample", "--changed", str(listing), str(site)), ctx.tools, None)


def mermaid_check(ctx: Context) -> int:
    """Render the Mermaid blocks the pull request adds or changes, which is every block when the base cannot vouch for the rest. The check exits 2
    when Docker could not run the image, which leaves no verdict, so that is unavailable and not a pass or a failure."""
    if not ctx.which("docker"):
        raise Unavailable("Docker is not installed, which runs the mermaid-cli image")
    code = ctx.run(ctx.module("doc_scripts.check_mermaid", "--base", ctx.base), ctx.tools, None)
    if code == MERMAID_NO_VERDICT:
        raise Unavailable("Docker could not run the mermaid-cli image")
    return code


def release_checksums(ctx: Context) -> int:
    """Every pinned release checksum and apt signing key against its publisher; both run, so one run reports both."""
    if ctx.env.get("CLAUDE_CODE_REMOTE") == "true":
        raise Unavailable("a hosted session holds no GitHub credential, which `gh attestation verify` needs")
    token = ctx.env.get("GH_TOKEN")
    if not token:
        try:
            token = ctx.capture(["gh", "auth", "token"], ctx.root).strip()
        except OSError, subprocess.CalledProcessError:
            token = ""
    if not token:
        raise Unavailable("GH_TOKEN is not set and `gh auth token` gave none")
    # The token goes to the children through their environment, not their arguments, where `ps` would show it.
    env = {**ctx.env, "GH_TOKEN": token}
    return first_failure(ctx.run(ctx.module("ci.checksums.verify"), ctx.tools, env), ctx.run(ctx.module("ci.checksums.aptkeys"), ctx.tools, env))


def secret_scan(ctx: Context) -> int:
    """gitleaks over every commit from the base to HEAD, as `pre-commit-checks` does: the pre-commit hook scans only what is staged, which a replay never has.

    The binary is the one the hook's environment compiled, so it is there only once `pre-commit` has installed that environment.
    """
    config = ctx.root / gitleaks_range.CONFIG
    try:
        gitleaks_range.binary(gitleaks_range.cache_dir(dict(ctx.env)), gitleaks_range.pinned_rev(config.read_text()))
    except (gitleaks_range.GitleaksUnavailableError, OSError) as error:
        raise Unavailable(f"the pinned gitleaks is not installed: {error}") from error
    return ctx.run(ctx.module("ci.scan.gitleaks_range", ctx.base, "HEAD"), ctx.tools, None)


JOBS: dict[str, Callable[[Context], int]] = {
    "shell-tests": shell_tests,
    "doc-site": doc_site,
    "mermaid-check": mermaid_check,
    "release-checksums": release_checksums,
    "secret-scan": secret_scan,
}


def main(argv: Sequence[str] | None = None, ctx: Context | None = None) -> int:
    parser = argparse.ArgumentParser(prog="land_series.jobs", description=__doc__.split("\n\n")[0])
    parser.add_argument("job", choices=sorted(JOBS))
    parser.add_argument("--base", default="origin/main", help="the commit the pull request is judged against, for the jobs that list what it changes")
    args = parser.parse_args(argv)
    context = ctx or Context(REPO_ROOT, args.base)
    try:
        return JOBS[args.job](context)
    except Unavailable as error:
        print(f"unavailable: {error}")
        return UNAVAILABLE


if __name__ == "__main__":
    raise SystemExit(main())
