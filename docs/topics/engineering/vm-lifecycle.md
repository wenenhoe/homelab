# VM lifecycle

`tools/vm_lifecycle/` creates a cloud VM, waits until it answers over ssh, runs a command on it and destroys it. It is built for landing a series from a VM, as [ADR 0056 (Workstation credentials)](../../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md) decides, and it holds nothing of that: it names no repository, no `land_series` and no credential for any service but the cloud it builds in, so another host that needs a throwaway VM calls it the same way. [`landing-from-a-vm.md`](landing-from-a-vm.md) is the first caller. The choice of the Google libraries is in [ADR 0104 (Python client libraries)](../../decisions/0104-which-client-library-each-external-service-uses/revision-001.md).

## The seam

[`provider.py`](../../../tools/vm_lifecycle/provider.py) defines four operations, `create`, `wait`, `run` and `destroy`, as `VmProvider`, and `built_vm`, a context manager that creates the VM, waits until it is ready and destroys it on the way out whatever happened inside. A caller builds a `VmRequest` (name, ssh user, the key for the run, an optional startup script and the command that says the VM is ready) and gets a `Vm` back. Google Compute Engine is the one implementation, `GoogleVmProvider` in [`google_cloud.py`](../../../tools/vm_lifecycle/google_cloud.py). A second cloud adds a second class with the same four methods when a second caller needs it.

## What it does

- **Key.** `ssh.generate_key` makes an RSA key for the run. Its public half goes into the VM's `ssh-keys` metadata and the private half stays in memory. It is never written to a file and goes when the process ends.
- **No identity on the VM.** The instance is created with no service account, so nothing on it can reach the project.
- **Zones.** `create` tries each machine type in each zone, in the order given, and moves on when a zone cannot serve the request (no capacity, a busy pool). A request the account may not make or that is malformed (`Forbidden`, `Unauthorized`, `BadRequest`) stops it at once, since another zone would answer the same.
- **Ready.** `wait` runs the request's ready command over ssh until it exits 0. While the VM boots, paramiko meets a timeout, then a refused connection, then an authentication failure before the guest agent has installed the key, and a startup script may still be running. All of those, and a command that exits non-zero, mean not yet. Any other error is raised.
- **User name.** The ssh user must not match a group already on the image. Ubuntu has `operator`, and the guest agent cannot create a user of that name, so every login fails.
- **Host key.** The VM's host key is trusted on first use, as every ssh call in the repo is ([ADR 0104](../../decisions/0104-which-client-library-each-external-service-uses/revision-001.md)).
- **Input and a terminal.** `run` takes the bytes to write to the command's stdin, so a file or a value reaches the VM in no argument. `ssh.interactive` runs a command on a terminal of the VM with the caller's keyboard and screen, for a command that prompts, and returns its exit status. A resize of the local terminal is not followed.
- **Progress.** Each step logs to the `vm_lifecycle` logger: the sign-in, each zone tried, each wait attempt with its reason, and the delete. `progress.show_progress` prints the loggers it is given with the time, and the live check calls it. A caller that wants none adds no handler.
- **Destroy.** `destroy` deletes the instance and treats one that is already gone as done. A delete that fails raises an error naming the VM and its zone, to be deleted by hand.

## Logging in to Google

[`gcloud_login.py`](../../../tools/vm_lifecycle/gcloud_login.py) signs in with the `gcloud` command-line tool, which must be on the machine for this step and no other. `logged_in_user` runs `gcloud auth login` with `CLOUDSDK_CONFIG` set to a new temporary directory, reads the access token into memory and deletes the directory when the block ends, so no token is left on the disk. `impersonate` then trades the user's credentials for those of a service account that holds only the Compute roles the run needs, and the libraries use those.

## Running it

A live check builds a VM, runs one command and destroys it. It needs the Google project, and a service account the signed-in user may impersonate with the Compute instance admin and service account user roles on the project:

```bash
# controller: paste alone; it waits for the project and the service account, signs in to Google in a browser, then builds a VM, runs one command on it and deletes it
read -r -p 'project: ' PROJECT && read -r -p 'service account: ' ACCOUNT && (cd tools && uv run python -m vm_lifecycle --project "$PROJECT" --service-account "$ACCOUNT" --command 'uname -a'); unset PROJECT ACCOUNT
```

It exits with the command's status, or 1 when the VM could not be built. The unit tests under `tools/tests/vm_lifecycle/` replace the Google and ssh calls with doubles bound to the real classes.
