"""Land a series from a VM built for the run.

    uv run python -m land_from_vm --project PROJECT --service-account ACCOUNT --client-id CLIENT_ID FILE.series [FILE.series ...]

It builds a VM in Google Cloud, installs the repository's checkout and pinned `uv` on it, uploads the series files, and runs `land_series`
on the VM's terminal under a GitHub App token the maintainer approves in a browser for the run. The VM and the temporary Google login are
deleted when it ends, however it ends. When every series has landed, the local series files are deleted too; `--keep` leaves them.
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
from pathlib import Path

from vm_lifecycle import ssh
from vm_lifecycle.gcloud_login import impersonate, logged_in_user
from vm_lifecycle.google_cloud import DEFAULT_ZONES, GoogleVmProvider
from vm_lifecycle.progress import show_progress
from vm_lifecycle.provider import VmError, VmRequest, built_vm

from land_from_vm import steps

REPO_URL = "https://github.com/wenenhoe/homelab.git"
SERIES_SUFFIX = ".series"


def git_identity() -> tuple[str, str]:
    """The name and email git on this machine commits as, which the VM's replay commits as too."""
    values = []
    for key in ("user.name", "user.email"):
        result = subprocess.run(["git", "config", "--get", key], capture_output=True, text=True, check=False)
        if result.returncode != 0 or not result.stdout.strip():
            raise VmError(f"git has no `{key}` here; set it with `git config --global {key} VALUE`")
        values.append(result.stdout.strip())
    return values[0], values[1]


def read_series(paths: list[Path]) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in paths:
        if path.suffix != SERIES_SUFFIX:
            raise VmError(f"{path} is not a `{SERIES_SUFFIX}` file")
        if path.name in files:
            raise VmError(f"two files are named {path.name}")
        try:
            files[path.name] = path.read_bytes()
        except OSError as error:
            raise VmError(f"{path} cannot be read: {error.strerror}") from error
    return files


def delete_series(paths: list[Path]) -> None:
    """Delete the series files that landed, as `land_series` deletes its own copies; one that cannot be deleted is named and left."""
    for path in paths:
        try:
            path.unlink()
        except OSError as error:
            print(f"land_from_vm: {path} landed but was not deleted: {error.strerror}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("series", nargs="+", type=Path, help="the series files to land, in order")
    parser.add_argument("--project", required=True)
    parser.add_argument("--service-account", required=True, help="the service account to impersonate, limited to Compute")
    parser.add_argument("--client-id", required=True, help="the GitHub App's client id; the App is installed on the repository")
    parser.add_argument("--keep", action="store_true", help="leave the series files on this machine after they landed")
    parser.add_argument("--repo-url", default=REPO_URL)
    parser.add_argument("--zones", nargs="+", default=list(DEFAULT_ZONES))
    parser.add_argument("--machine-types", nargs="+", default=list(steps.MACHINE_TYPES))
    args = parser.parse_args(argv)
    show_progress("vm_lifecycle", "land_from_vm")
    log = logging.getLogger("land_from_vm")
    try:
        files = read_series(args.series)
        name, email = git_identity()
        with logged_in_user() as user:
            provider = GoogleVmProvider(args.project, impersonate(user, args.service_account), args.zones, args.machine_types, disk_gb=steps.DISK_GB)
            request = VmRequest(
                f"land-from-vm-{int(time.time())}", steps.SSH_USER, ssh.generate_key(), startup_script=steps.STARTUP_SCRIPT, ready_command=steps.READY_COMMAND
            )
            with built_vm(provider, request) as vm:
                timing = provider.run(vm, steps.TIMING_COMMAND)
                for line in steps.timing_lines(timing.stdout) if timing.status == 0 else []:
                    log.info("first boot, %s", line)
                log.info("cloning the repository and installing its environment on the VM")
                setup = provider.run(vm, steps.checkout_command(args.repo_url), stdin=steps.CHECKOUT_SCRIPT.encode())
                if setup.status != 0:
                    raise VmError(f"the checkout failed on the VM ({setup.status}): {setup.stderr[-1500:]}")
                for file_name, data in files.items():
                    log.info("uploading %s (%d bytes)", file_name, len(data))
                    stored = provider.run(vm, steps.upload_command(file_name), stdin=data)
                    if stored.status != 0:
                        raise VmError(f"{file_name} was not stored on the VM: {stored.stderr}")
                log.info("landing on the VM's terminal")
                status = ssh.interactive(vm.host, vm.user, vm.key, steps.land_command(args.client_id, name, email))
            if status == 0 and not args.keep:
                delete_series(args.series)
            return status
    except VmError as error:
        print(f"land_from_vm: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
