# Landing from a VM

`tools/land_from_vm` lands a series from a VM built for the run, so the maintainer's laptop holds no GitHub push credential and no `gh` login ([ADR 0056 (Workstation credentials)](../../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md)). It is the path while [Gatehouse](../../projects/gatehouse.md) is not built, and the path when it is down. It builds the VM with [`vm-lifecycle.md`](vm-lifecycle.md) and runs [`land_series`](landing-a-series.md) on it.

## What it needs

- The Google project, a service account in it limited to Compute that the maintainer's account may impersonate, and `gcloud` on the laptop for the sign-in ([`vm-lifecycle.md`](vm-lifecycle.md#logging-in-to-google)).
- The GitHub App that Gatehouse uses, `gatehouse-app`, installed on this repository with device flow enabled. Its client id is not a secret. The App never holds a standing token: each run asks for one.
- `git` on the laptop with `user.name` and `user.email` set. The VM's replay commits as that identity.
- The `.series` files to land.

## What it does

1. Signs in to Google with `gcloud` into a temporary directory and impersonates the service account.
2. Creates a VM with no service account attached and a key generated for the run. The first boot installs `git` and `curl`, and no compiler.
3. Clones the repository onto the VM and installs the `uv` release that the `cd_agent` role pins, checking its sha256, and the `gh` release pinned in `steps.py` the same way (Ubuntu's package is too old for `gh pr checks --json`), then runs `uv sync --locked --only-group land`, which installs `pyyaml` and `requests` and what they need, all as wheels. `uv` fetches the Python the repository asks for.
4. Uploads each series file over ssh, on stdin.
5. Runs `land_from_vm.on_host` on the VM, on the laptop's terminal. It prints a code and an address, the maintainer approves the code in a browser, and GitHub issues a user token that expires after eight hours. `land_series --ci-only --land` then runs with the token in its environment, and asks what it always asks: the stop list once, then each merge.
6. Deletes the VM and the temporary Google directory, however the run ended. When the landing exited 0, it then deletes the series files on the laptop, as `land_series` deletes its own copies; `--keep` leaves them, and a landing that did not finish leaves them whatever the flag.

The token lives in the memory of the VM's processes. `gh` reads it from `GH_TOKEN` and git asks `gh` for it through an environment-set credential helper, so no file on the VM holds it. The refresh token GitHub sends with it is never read. Revoking a user token needs the App's client secret, which the laptop does not hold, so the token ends by expiring or by the maintainer revoking the App's authorization in GitHub's settings. The VM it ran on is gone within the hour.

The laptop holds a Google sign-in for the length of the run and the SSH key for the VM in memory, and neither is written to a file.

## Running it

The three values are the project, the service account and the App's client id. The series files are the ones the session handed over:

```bash
# controller: paste alone; it waits for the three values and the series file, signs in to Google in a browser, builds the VM, then asks you to approve a code in a browser
read -r -p 'project: ' PROJECT && read -r -p 'service account: ' ACCOUNT && read -r -p 'GitHub App client id: ' CLIENT_ID && read -r -p 'series file: ' SERIES && (cd tools && uv run python -m land_from_vm --project "$PROJECT" --service-account "$ACCOUNT" --client-id "$CLIENT_ID" "$SERIES"); unset PROJECT ACCOUNT CLIENT_ID SERIES
```

It prints each step with the time. It exits with `land_series`'s status, or 1 when it could not build the VM, reach it or store a file on it.

## The machine

The VM is an `e2-micro`, which the free tier covers in `us-west1`, `us-central1` and `us-east1`, with a 30 GB standard disk, and an `e2-small` when no zone has an `e2-micro`. An `e2-small` is billed, at a few cents an hour. Each machine type is tried in each zone of those three regions, in order, and `--machine-types` replaces the list. A run lasts as long as the replay and the checks the layers wait on.

The first boot gives the VM memory beyond its 1 GB: a 4 GB swap file on the disk. The machine is slow, so it runs as little as it can. The boot marks each phase (swap, `apt-get update`, the install) with the seconds since the machine booted, and the run prints them once the VM is ready, so the time it waits for is seen as swap and apt and not as one number. A first run took 6 minutes to ready, which is the time a baked image would remove.

The VM runs no check but the project scope check, and no Docker. The replay is [`land_series --ci-only`](landing-a-series.md#replay): it applies each patch, runs the project scope check, asks the stop list once, and runs no pre-commit hook, no unit test and no pre-push hook. Installing the hooks' environments took about twenty minutes on this machine and one of them needs Docker. The pull request's required checks in CI gate each merge instead.

What that gives up: a layer that fails CI stops the run with the earlier layers already merged, and each merge is a deploy. `deliver_series` has already replayed the series in full before it leaves the agent's session, so a failure here is a difference between that replay and CI.

## What is not covered

- The private security repository. It takes an mbox file with `git am`, not a series, and its path is Gatehouse's profile for it ([ADR 0114 (Remote series landing)](../../decisions/0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md)).
- The terminal's size is taken when the session starts, and a resize is not followed.
