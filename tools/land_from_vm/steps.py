"""What runs on the VM: its first-boot setup, the checkout and `uv`, where the series go, and the command that lands them.

The scripts are plain text and the values in them are quoted, so a path or a name with a space or a quote in it cannot change what runs.
"""

from __future__ import annotations

import shlex

SSH_USER = "lander"
READY_FILE = "/var/lib/land-from-vm-ready"
READY_COMMAND = f"test -f {READY_FILE}"
SERIES_DIR = "series"
CHECKOUT = "homelab"
# The free-tier e2-micro first, then the next size up, as ADR 0056 decides. The VM gets swap at first boot for the replay's peak.
MACHINE_TYPES = ("e2-micro", "e2-small")
SWAP_FILE_GB = 4
DISK_GB = 30

# Runs as root at first boot. `gh` is Ubuntu's own package, so no third-party key or repository is trusted. `build-essential` is for the
# locked dependencies that ship no wheel for this Python and are built on install (`crc32c`, through `oci`).
# Memory: a file of swap on the disk, behind compressed swap in RAM (zram) that is used first. The zram package is a convenience, so a
# VM without it still comes up with the file.
STARTUP_SCRIPT = f"""#!/bin/bash
set -eu
export DEBIAN_FRONTEND=noninteractive
fallocate -l {SWAP_FILE_GB}G /swapfile
chmod 600 /swapfile
mkswap -q /swapfile
swapon --priority 1 /swapfile
sysctl -q vm.swappiness=100
apt-get update -qq
apt-get install -y -qq git curl ca-certificates python3 gh build-essential
apt-get install -y -qq zram-config || echo "no zram: swap is the file alone"
touch {READY_FILE}
"""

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
rm -rf "$dir"
export PATH="$HOME/.local/bin:$PATH"
uv sync --locked
"""


def checkout_command(repo_url: str) -> str:
    """The command that clones the repository and installs its environment; the script itself goes in on stdin."""
    return f"REPO_URL={shlex.quote(repo_url)} bash -s"


def upload_command(name: str) -> str:
    """The command that stores the file arriving on stdin as `name` in the series directory."""
    return f"mkdir -p {SERIES_DIR} && cat > {SERIES_DIR}/{shlex.quote(name)}"


def land_command(client_id: str, committer_name: str, committer_email: str) -> str:
    """The command that runs on the VM's terminal: it asks GitHub for a token, then lands what is in the series directory."""
    environment = f"GIT_COMMITTER_NAME={shlex.quote(committer_name)} GIT_COMMITTER_EMAIL={shlex.quote(committer_email)}"
    return (
        f'export PATH="$HOME/.local/bin:$PATH" && cd "$HOME/{CHECKOUT}/tools" && '
        f'{environment} uv run python -m land_from_vm.on_host --client-id {shlex.quote(client_id)} --dir "$HOME/{SERIES_DIR}"'
    )
