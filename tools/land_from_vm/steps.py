"""What runs on the VM: its first-boot setup, the checkout and `uv`, where the series go, and the command that lands them.

The scripts are plain text and the values in them are quoted, so a path or a name with a space or a quote in it cannot change what runs.
"""

from __future__ import annotations

import shlex

SSH_USER = "lander"
READY_FILE = "/var/lib/land-from-vm-ready"
READY_COMMAND = f"test -f {READY_FILE}"
# One line per first-boot phase: its name and the seconds since the machine booted, so the run can show where the boot spends its time.
TIMING_FILE = "/var/lib/land-from-vm-timing"
TIMING_COMMAND = f"cat {TIMING_FILE}"
SERIES_DIR = "series"
CHECKOUT = "homelab"
# The free-tier e2-micro first, then the next size up, as ADR 0056 decides. The VM gets swap at first boot.
MACHINE_TYPES = ("e2-micro", "e2-small")
SWAP_FILE_GB = 4
DISK_GB = 30

# Runs as root at first boot. The VM runs no check and no
# compiler: the replay is `--ci-only` and the environment is the `land` dependency group, whose packages ship wheels. `uv` fetches its own Python.
# Memory: a file of swap on the disk, for the replay's peak on a machine with one gigabyte.
STARTUP_SCRIPT = f"""#!/bin/bash
set -eu
export DEBIAN_FRONTEND=noninteractive
mark() {{ echo "$1 $(cut -d' ' -f1 /proc/uptime)" >> {TIMING_FILE}; }}
mark started
fallocate -l {SWAP_FILE_GB}G /swapfile
chmod 600 /swapfile
mkswap -q /swapfile
swapon --priority 1 /swapfile
sysctl -q vm.swappiness=100
mark swap
apt-get update -qq
mark apt-update
apt-get install -y -qq git curl ca-certificates
mark apt-install
touch {READY_FILE}
"""

# The `gh` release the landing needs: Ubuntu's own package is too old for `gh pr checks --json`. The checksum is from the release's
# `gh_<version>_checksums.txt`, which the publisher serves beside the tarball.
GH_VERSION = "2.108.0"
GH_SHA256 = "09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e"

# Reads the `uv` release and its checksum from the checkout's `cd_agent` defaults, the pin the operator host installs from as well.
CHECKOUT_SCRIPT = f"""set -eu
git clone --quiet "$REPO_URL" "$HOME/{CHECKOUT}"
cd "$HOME/{CHECKOUT}"
defaults=ansible/roles/cd_agent/defaults/main.yaml
version=$(sed -n 's/^cd_agent_uv_version: "\\(.*\\)"$/\\1/p' "$defaults")
sha256=$(sed -n 's/^cd_agent_uv_sha256: "\\(.*\\)"$/\\1/p' "$defaults")
test -n "$version" && test -n "$sha256"
dir=$(mktemp -d)
curl -fsSL -o "$dir/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/${{version}}/uv-x86_64-unknown-linux-gnu.tar.gz"
echo "${{sha256}}  $dir/uv.tar.gz" | sha256sum -c
mkdir -p "$HOME/.local/bin"
tar -xzf "$dir/uv.tar.gz" --strip-components=1 -C "$HOME/.local/bin"
gh_tar="$dir/gh.tar.gz"
curl -fsSL -o "$gh_tar" "https://github.com/cli/cli/releases/download/v{GH_VERSION}/gh_{GH_VERSION}_linux_amd64.tar.gz"
echo "{GH_SHA256}  $gh_tar" | sha256sum -c
tar -xzf "$gh_tar" --strip-components=2 -C "$HOME/.local/bin" "gh_{GH_VERSION}_linux_amd64/bin/gh"
rm -rf "$dir"
export PATH="$HOME/.local/bin:$PATH"
uv sync --locked --only-group land
"""


def timing_lines(output: str) -> list[str]:
    """The first-boot phases as `phase: seconds since boot (+seconds in the phase)`, from the timing file's text; a line that is not a phase is dropped."""
    lines, previous = [], 0.0
    for line in output.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        try:
            at = float(parts[1])
        except ValueError:
            continue
        lines.append(f"{parts[0]}: {at:.0f}s since boot (+{at - previous:.0f}s)")
        previous = at
    return lines


def checkout_command(repo_url: str) -> str:
    """The command that clones the repository and installs the `land` environment; the script itself goes in on stdin."""
    return f"REPO_URL={shlex.quote(repo_url)} bash -s"


def upload_command(name: str) -> str:
    """The command that stores the file arriving on stdin as `name` in the series directory."""
    return f"mkdir -p {SERIES_DIR} && cat > {SERIES_DIR}/{shlex.quote(name)}"


def land_command(client_id: str, committer_name: str, committer_email: str) -> str:
    """The command that runs on the VM's terminal: it asks GitHub for a token, then lands what is in the series directory."""
    environment = f"GIT_COMMITTER_NAME={shlex.quote(committer_name)} GIT_COMMITTER_EMAIL={shlex.quote(committer_email)}"
    return (
        f'export PATH="$HOME/.local/bin:$PATH" && cd "$HOME/{CHECKOUT}/tools" && '
        f'{environment} uv run --only-group land python -m land_from_vm.on_host --client-id {shlex.quote(client_id)} --dir "$HOME/{SERIES_DIR}"'
    )
