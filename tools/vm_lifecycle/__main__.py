"""A live check of the lifecycle: build a VM, run one command on it, destroy it.

uv run python -m vm_lifecycle --project PROJECT --service-account ACCOUNT [--command 'uname -a']
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from vm_lifecycle import ssh
from vm_lifecycle.gcloud_login import impersonate, logged_in_user
from vm_lifecycle.google_cloud import GoogleVmProvider
from vm_lifecycle.provider import VmError, VmRequest, built_vm

ZONES = [
    "us-west1-a",
    "us-west1-b",
    "us-west1-c",
    "us-central1-a",
    "us-central1-b",
    "us-central1-c",
    "us-central1-f",
    "us-east1-b",
    "us-east1-c",
    "us-east1-d",
]
MACHINE_TYPES = ["e2-micro", "e2-small"]
# Not `operator`: Ubuntu has a group of that name, so the guest agent cannot create the user and every login fails.
SSH_USER = "vmcheck"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True)
    parser.add_argument("--service-account", required=True, help="the service account to impersonate, limited to Compute")
    parser.add_argument("--command", default="uname -a")
    parser.add_argument("--zones", nargs="+", default=ZONES)
    parser.add_argument("--machine-types", nargs="+", default=MACHINE_TYPES)
    args = parser.parse_args(argv)
    progress = logging.StreamHandler()
    progress.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
    logging.getLogger("vm_lifecycle").addHandler(progress)
    logging.getLogger("vm_lifecycle").setLevel(logging.INFO)
    try:
        with logged_in_user() as user:
            provider = GoogleVmProvider(args.project, impersonate(user, args.service_account), args.zones, args.machine_types)
            request = VmRequest(f"vm-check-{int(time.time())}", SSH_USER, ssh.generate_key())
            with built_vm(provider, request) as vm:
                result = provider.run(vm, args.command)
                print(f"{vm.name} in {vm.zone}: `{args.command}` exited {result.status}\n{result.stdout}{result.stderr}")
                return result.status
    except VmError as error:
        print(f"vm_lifecycle: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
