"""python3 -m cloud_session.install

Installs what Molecule and a series replay need in a new cloud session, which the SessionStart hook does not
(docs/topics/engineering/hosted-sessions.md): `ssh-keygen` when the machine has none, the locked development dependencies, then the two Galaxy
collection files `molecule-test-all.sh` and the scenarios read. It stops at the first step that fails and exits with that step's status.

Standard library only: it runs on the machine's own python3 before anything is installed.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
# ansible/tests/test_restore_all.py signs archives with `ssh-keygen -Y sign`; a new session has none, and without it those tests fail
# with a bare FileNotFoundError.
SSH_KEYGEN: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("the package lists", ("apt-get", "update"), "."),
    ("ssh-keygen, from openssh-client", ("apt-get", "install", "-y", "--no-install-recommends", "openssh-client"), "."),
)
GALAXY = ("uv", "run", "ansible-galaxy", "collection", "install", "-r")
# Each with the directory, from the checkout's root, it runs in.
STEPS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("the locked development dependencies", ("uv", "sync", "--locked", "--group", "dev"), "."),
    ("the collections of the playbooks", (*GALAXY, "requirements.yml"), "ansible"),
    ("the collections of the Molecule helpers", (*GALAXY, "roles/molecule_helpers/requirements.yml"), "ansible"),
)


def install(
    repo: Path = REPO_ROOT,
    run: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run,
    which: Callable[[str], str | None] = shutil.which,
) -> int:
    steps = STEPS if which("ssh-keygen") else (*SSH_KEYGEN, *STEPS)
    for name, command, where in steps:
        print(f"- {name}", flush=True)
        status = run(list(command), cwd=repo / where, check=False).returncode
        if status != 0:
            print(f"FAILED: {' '.join(command)} exited {status}", file=sys.stderr)
            return status
    return 0


if __name__ == "__main__":
    sys.exit(install())
