"""Runs on the VM built for the run, on its terminal: ask GitHub for a token for this run and land the series with it.

The token lives in this process and the environment of the commands it starts. It is written nowhere, and git reads it through `gh`, so
no file on the VM holds it. It expires after eight hours, and the VM is deleted long before.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import requests

from land_from_vm import device_flow


def landing_environment(token: str) -> dict[str, str]:
    """The environment `land_series` runs in: `gh` reads the token, and git asks `gh` for it over HTTPS."""
    return {
        **os.environ,
        "GH_TOKEN": token,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "credential.https://github.com.helper",
        "GIT_CONFIG_VALUE_0": "!gh auth git-credential",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client-id", required=True, help="the GitHub App's client id")
    parser.add_argument("--dir", type=Path, required=True, help="where the series files are")
    args = parser.parse_args(argv)
    with requests.Session() as session:
        try:
            grant = device_flow.request_grant(session, args.client_id)
            print(
                f"\nOpen {grant.verification_uri} and enter {grant.user_code}\nto approve this landing; the code lasts {grant.expires_in // 60} minutes.\n",
                flush=True,
            )
            token = device_flow.wait_for_token(session, args.client_id, grant)
        except device_flow.DeviceFlowError as error:
            print(f"land_from_vm: {error}", file=sys.stderr)
            return 1
    print("Approved. Landing the series.\n", flush=True)
    return subprocess.run(
        [sys.executable, "-m", "land_series", "--ci-only", "--dir", str(args.dir), "--land"], env=landing_environment(token), check=False
    ).returncode


if __name__ == "__main__":
    sys.exit(main())
