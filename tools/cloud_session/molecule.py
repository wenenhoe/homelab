"""python3 -m cloud_session.molecule [molecule-test-all.sh arguments]

Runs `ansible/scripts/molecule-test-all.sh` in a cloud session on a copy of the working tree that has the IPv6 edits of `cloud_session.ipv6`
(docs/topics/engineering/hosted-sessions.md), and removes the copy afterwards. The checkout is not edited, so nothing of the edits can reach a
commit, and the copy has the session's uncommitted changes, so a scenario is run as it is being written. The edits are those of the roles the
arguments name, or every edit when they name none, and a run whose roles need none is the script in the checkout itself. The copy takes the
checkout's virtualenv from `uv sync`, and the arguments are the script's own, `compose -s volumes` for one scenario of one role.

Standard library only: it runs on the machine's own python3 before anything is installed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from cloud_session import ipv6

REPO_ROOT = Path(__file__).resolve().parents[2]
# The virtualenv is the checkout's own, reached by PATH; the other directories are what a run leaves or a tool caches.
NOT_COPIED = shutil.ignore_patterns(".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache")


def roles_named(repo: Path, arguments: Sequence[str]) -> list[str]:
    """The arguments that are a role of the checkout, which is how the script is given the roles to run."""
    return [argument for argument in arguments if (repo / "ansible/roles" / argument).is_dir()]


def run_script(root: Path, repo: Path, arguments: Sequence[str], environ: Mapping[str, str]) -> int:
    """The script of the checkout at `root`, with the virtualenv of `repo`, which a copy does not have."""
    venv = repo / ".venv"
    env = {**environ, "PATH": f"{venv / 'bin'}{os.pathsep}{environ.get('PATH', '')}", "VIRTUAL_ENV": str(venv)}
    return subprocess.run(["./scripts/molecule-test-all.sh", *arguments], cwd=root / "ansible", env=env, check=False).returncode


def run(arguments: Sequence[str], repo: Path = REPO_ROOT, environ: Mapping[str, str] = os.environ) -> int:
    """The script's exit status, or 2 when an edit no longer finds its text. A run whose roles need no edit is the script in the checkout."""
    roles = roles_named(repo, arguments)
    if not ipv6.needed(roles):
        print("cloud_session.molecule: no edit for the kernel's missing IPv6 applies to these roles, so the script runs in the checkout")
        return run_script(repo, repo, arguments, environ)
    with tempfile.TemporaryDirectory(prefix="homelab-session-") as scratch:
        # With its .git, which the script reads to find the repository's top level and so the Molecule base config.
        copy = Path(scratch) / "checkout"
        shutil.copytree(repo, copy, symlinks=True, ignore=NOT_COPIED)
        try:
            applied = ipv6.apply(copy, roles)
        except RuntimeError as error:
            print(f"cloud_session.molecule: {error}", file=sys.stderr)
            return 2
        print(f"cloud_session.molecule: {len(applied)} edits for the kernel's missing IPv6, made to a copy and not to the checkout:")
        for edit in applied:
            print(f"- {edit.path} ({edit.why})")
        return run_script(copy, repo, arguments, environ)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
