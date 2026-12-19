# CD Agent Host: The `cd_agent` Role

`ansible/roles/cd_agent` builds the host side of a polling CD agent: one sandboxed systemd unit and timer per job, each running as its own unprivileged user, and `sshd` accepting only the operator host. Each unit runs the poll, decide and run step in [`cd-agent-runner.md`](cd-agent-runner.md), and the role installs the `uv` that the runner's [toolchain step](cd-agent-runner.md#toolchain) uses. The role is the mechanism only. The jobs themselves (names, commands, schedules) are the `cd_agent_jobs` data a caller passes in. The `cd_agent` inventory group (VM 253, `192.168.25.3`) and `playbooks/cd-agent.yaml` apply it. No host runs the role, and [ADR 0044 (CD agent trigger)](../../decisions/0044-prod-automation-trigger-and-execution/revision-000.md) describes a different design for the CD host.

## Applying it

From the operator host, in `ansible/`:

```sh
ansible-playbook playbooks/cd-agent.yaml
```

The VM must already exist with the `cdadmin` user, the operator host's key, and sudo; the role creates none of that. `host_key_checking` is on, so the operator host needs the VM's host key in its `known_hosts`. The play targets only the `cd_agent` group, which is in none of `managed_hosts`, `app_hosts` or `patched_hosts`, and it needs no secrets: the host is addressed by IP. Run from the agent itself it stops, as described under [the guard](#the-cd-agent-never-provisions-itself).

The group's variables, in `ansible/inventory/group_vars/cd_agent.yaml`, set the operator address (`192.168.25.2`), the one admin user and these jobs:

| Job | Runs | Command, from a checkout of `origin/main` |
| :--- | :--- | :--- |
| `deploy` | A minute after boot, then 5 minutes after each run ends; acts only when `main` has a commit it has not deployed | `ansible-playbook playbooks/deploy.yaml` in `ansible/`, with `ansible/requirements.yml`'s collections |
| `maintenance` | The 1st and 15th of each month at 03:00 | `ansible-playbook playbooks/maintenance.yaml` in `ansible/`, with the same collections |
| `credential-expiry` | Weekly, Monday at 00:00 | `python -m cloud_credentials.check_credential_expiry` in `tools/` |
| `rotation` | The 8th of each month at 02:00 | `python -m cloud_credentials.rotate_leaf_keys` in `tools/`, which rotates the leaf credentials ([`rotation.md`](../security/cloud-credentials/rotation.md#rotation)) |
| `redeploy-storage` | When `rotation` ends, however it ends; no timer | `ansible-playbook playbooks/deploy.yaml --limit storage,localhost` in `ansible/`, with the same collections, and without waiting for a new commit |

Each command runs through [`toolchain.py`](cd-agent-runner.md#toolchain). `storage` takes a rotated write key only when `deploy.yaml` next renders its `rclone.conf`, which is what `redeploy-storage` does. The 8th at 02:00 is clear of `maintenance` (the 1st and 15th) and leaves the redeploy finished before `cloud_sync`'s 06:00 run. `rotation` keeps the default timeout, which is also the lifetime of its AppRole token ([`openbao-cd-agent-approles.md`](../security/openbao/openbao-cd-agent-approles.md#creating-the-roles)).

To see the schedule, run a job now and follow it, on the agent host:

```bash
systemctl list-timers 'cd-agent-*'
```

```bash
job=credential-expiry
sudo systemctl start "cd-agent-$job.service"
```

```bash
job=credential-expiry
sudo journalctl -u "cd-agent-$job.service" -n 100 --no-pager
```

How a rotation reaches `storage`:

```mermaid
flowchart LR
    rotation["rotation job"] -- "ends, success or not" --> redeploy["redeploy-storage"]
    redeploy --> conf["storage's rclone.conf rendered"]
    conf --> sync["cloud_sync uses the new key"]
```

## Variables

These four have no default, and the role stops on the first check that finds one missing or malformed:

| Variable | Holds |
| :--- | :--- |
| `cd_agent_runner_source_dir` | The controller's path to `tools/cd_agent/`; the role copies `__init__.py`, `run_job.py` and `toolchain.py` from it. |
| `cd_agent_operator_address` | The one IPv4 address `sshd` accepts. A pattern, CIDR range or out-of-range octet is refused, because the value is written into `sshd`'s configuration. |
| `cd_agent_admin_users` | The only users `sshd` lets in: plain names, none of them a job's user. |
| `cd_agent_jobs` | One entry per job, with unique names. |

A job is `name` (`[a-z][a-z0-9-]{0,22}`), `command` (an argument list), at most one of `poll_interval` (`5min`: the first run is a minute after boot, then that long after each run ends) and `on_calendar` (a systemd calendar expression), and optionally `cwd`, `on_change`, `successors` ([below](#chains)), `heartbeat` ([below](#heartbeats)) and `timeout` (default `cd_agent_default_timeout`, `1h`). `cwd` and `on_change` are the runner's `--cwd` and `--on-change`.

Other variables:

| Variable | Default and role |
| :--- | :--- |
| `cd_agent_repo_url` | This repository's HTTPS URL. |
| `cd_agent_uv_version`, `cd_agent_uv_sha256` | Pin the `uv` release, downloaded only if its sha256 matches. Renovate moves both in one PR, reading the sha256 from the file published beside the release asset; by hand, bump them together. |
| `cd_agent_rclone_version`, `cd_agent_rclone_sha256` | Pin the `rclone` release the same way. The sha256 is the `linux-amd64.zip` line of the release's signed `SHA256SUMS`. Renovate moves the version with the `rclone` images in `cloud_sync` and `backup_agent`, taking the sha256 from the digest GitHub lists for that zip. [`test_cd_agent_rclone_pin.py`](../../../ansible/tests/test_cd_agent_rclone_pin.py) fails when the version leaves the minor release `cloud_sync`'s image runs. |
| `cd_agent_controller_machine_id` | The `/etc/machine-id` of the host running Ansible; overridden only to test the guard below. |
| `cd_agent_opt_dir`, `cd_agent_etc_dir`, `cd_agent_credentials_root`, `cd_agent_state_root` | The directories described below. |

## What a job gets

For a job named `deploy`:

| Path or name | Holds |
| :--- | :--- |
| `cd-agent-deploy` (user and group) | A system user with `/usr/sbin/nologin` as its shell and its state directory as its home. |
| `/var/lib/cd-agent/deploy` | The runner's state directory ([`cd-agent-runner.md`](cd-agent-runner.md#state-directory)), mode `0700`, owned by the job's user. |
| `/etc/cd-agent/credentials/deploy` | Where the job's credential files go, mode `0700`, owned by the job's user. The directory keeps every other user out whatever a file's own mode. The role creates the directory and no files; delivery is the AppRoles work ([`cd-agent.md`](../../projects/cd-agent.md)). The job's unit sets `HOMELAB_SECRETS_DIR` to it, so the job reads its OpenBao credential and `main-domain` from there ([`openbao-cd-agent-approles.md`](../security/openbao/openbao-cd-agent-approles.md)). |
| `cd-agent-deploy.service`, `cd-agent-deploy.timer` | The job's units in `/etc/systemd/system`. |

`/etc/cd-agent/credentials` is mode `0711`, so a job's user can reach its own directory but not list the others.

The runner (`run_job.py`) and the toolchain step (`toolchain.py`) are installed under `/opt/cd-agent/lib/cd_agent/`, owned by root and mode `0644`. They are copied from the controller's checkout when the role runs, not fetched, so the code that decides what runs is never replaced by what it fetches. A change to `tools/cd_agent/` reaches the host the next time the role is applied.

`uv` is unpacked under `/opt/cd-agent/uv/<version>/` and linked at `/opt/cd-agent/bin/uv`, root-owned and not writable by any job's user. Each unit's `PATH` starts with `/opt/cd-agent/bin`, so a job's command, and the toolchain step, find it. `rclone` is unpacked under `/opt/cd-agent/rclone/<version>/` and linked at `/opt/cd-agent/bin/rclone` the same way, so the leaf-key verification in [`rotation.md`](../security/cloud-credentials/rotation.md) finds the binary it runs. A job's environment lives in its own state directory.

## The unit

Each service is `Type=oneshot` and runs the runner as the job's user, with the job's `command` after `--`. The unit sandboxes the job:

- The filesystem is read-only except the job's own state directory (`ProtectSystem=strict`, `ReadWritePaths=`), with a private `/tmp` and no devices.
- No privilege gain: `NoNewPrivileges`, an empty capability set, `RestrictSUIDSGID`, and a `@system-service` system-call filter.
- Network limited to `AF_UNIX`, `AF_INET` and `AF_INET6`; namespaces, kernel tunables and modules, the clock and other users' processes are out of reach.
- Files the job creates are `0077` by default.
- `PATH` starts at `/opt/cd-agent/bin`, and the runner sets `CD_AGENT_STATE_DIR`.

`systemd-analyze security` rates a unit 1.5 (OK). `SuccessExitStatus=75` makes a run that finds the job's lock held a success, not a failure. Command arguments are quoted into `ExecStart`, with `%` and `$` doubled and newlines written as `\n`, so a multi-line `sh -c` script runs as written.

## Chains

A job's `successors` are the jobs systemd starts when it ends ([ADR 0074 (Job chaining)](../../decisions/0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md)). The role writes `OnSuccess=` and `OnFailure=` for each into the job's unit, so a successor follows however the predecessor ends: a run can have revoked a credential and then failed.

A successor is an ordinary job with its own user, state directory and credentials, and its own fetch and clean checkout of `origin/main`. It never sees its predecessor's tree, state or environment, and only the fact that the predecessor ended reaches it. It must therefore be idempotent. A job that has no timer is started only as a successor: it gets a unit and no timer, and a job may have both.

Before it installs anything the role refuses a successor that is no job, successors that are not a list of names, a cycle, and a job that has neither a timer nor a predecessor, so nothing would ever start it (`cd_agent_chain_errors`, in [`ansible/filter_plugins/cd_agent_chain.py`](../../../ansible/filter_plugins/cd_agent_chain.py)). The chain is the operator's data in `cd_agent_jobs`, applied when provisioning, and nothing read from a fetched commit can add or change one. `rotation` is the one job with a successor, `redeploy-storage`. A unit test over the inventory ([`test_cd_agent_inventory.py`](../../../ansible/tests/test_cd_agent_inventory.py)) fails if that chain is invalid, if `redeploy-storage` gains a timer or `on_change`, or if its `--limit` is anything but `storage,localhost`.

## `sshd`

The role writes `/etc/ssh/sshd_config.d/00-cd-agent.conf`, validated with `sshd -t` before it is installed:

```text
AllowUsers <cd_agent_admin_users>
Match Address *,!<cd_agent_operator_address>
    DenyUsers *
```

It sorts first, so it is read before any other drop-in, and `DenyUsers` takes precedence over an `AllowUsers` a later file adds. To check a host, ask `sshd` what applies to a connection from a given address:

```sh
# the operator host's address; probe again with any other
addr=192.168.25.2
sshd -T -C "user=cdadmin,addr=$addr,host=probe,laddr=192.168.25.3,lport=22" | grep -E '^(allow|deny)users'
```

The operator host's address prints `allowusers` only; any other address also prints `denyusers *`. This host's other listening ports are not the role's concern: nothing it installs listens. The probe from another host in the VLAN, which [`cd-agent.md`](../../projects/cd-agent.md) requires, is a separate check.

## The CD agent never provisions itself

Before anything else changes, the role reads `/etc/machine-id` on the host it is configuring and on the host running Ansible, and stops if they match. Machine ids, not hostnames or addresses, so an SSH connection from the agent to itself is caught too; run it from the operator host. A controller with no `/etc/machine-id` also stops the run, since the check cannot be made.

## Also applied

The role installs `git`, `python3`, `unzip`, `openssh-client`, `openssh-server` and the pinned `uv` and `rclone` (x86_64 only), and includes [`host_hardening`](../infra/host-hardening.md).

## Heartbeats

A job with `heartbeat: <id>` (a `heartbeat_jobs` id) gets a root-run `gatus-push-<id>.service` that its unit starts on success only, so a failed or missing run is what Gatus alerts on ([`gatus.md`](../monitoring/gatus.md#pushing-from-a-job)). The sandboxed job never holds the token. No job names one yet, because an endpoint nothing pushes to alerts after its first interval.

To give `credential-expiry` one:

1. Add `{id: cd-agent-credential-expiry, group: backups, period_minutes: 10080}` to `heartbeat_jobs`.
2. Add `gatus-token-cd-agent-credential-expiry` to the secret catalog (`source: hex`, `length: 64`, `store: openbao`, `scope: hosts/security`).
3. Add `heartbeat: cd-agent-credential-expiry` to the job.
4. Deploy `security` (`--limit security,localhost`), then apply this role.

The role installs the unit and creates `/etc/gatus-push` (`0700`, root) and no file in it, like the credential directories. Write the token once, after the role has run. `sudo` on the host needs a terminal, so the token goes into a temporary file first, from a `vault-bootstrap` session on the operator host ([`openbao-cd-agent-approles.md`](../security/openbao/openbao-cd-agent-approles.md)):

```sh
bao kv get -mount=secret -field=value hosts/security/gatus-token-cd-agent-credential-expiry \
  | ssh cdadmin@192.168.25.3 'umask 077; cat > ~/.gatus-token'
```

Then on the CD agent host (`ssh -t cdadmin@192.168.25.3`):

```sh
t=$(cat ~/.gatus-token)
printf 'header = "Authorization: Bearer %s"\n' "$t" \
  | sudo tee /etc/gatus-push/cd-agent-credential-expiry.curlrc >/dev/null
sudo chmod 600 /etc/gatus-push/cd-agent-credential-expiry.curlrc
unset t; shred -u ~/.gatus-token
```

The URL is in the unit, so the file holds only the header.

Until the file exists the push fails and the endpoint alerts after its first missed interval.

## Not done by the role

- Credential files, and the copy of step-ca's root certificate a job verifies OpenBao against. Delivery is [`cd-agent.md`](../../projects/cd-agent.md)'s.
- Failure alerts, and heartbeats until a job names one ([above](#heartbeats)); both depend on [ADR 0072 (Job heartbeats)](../../decisions/0072-detecting-scheduled-jobs-that-stop-running/revision-000.md)'s mechanism.
- Removing a job dropped from `cd_agent_jobs`: its user, units and directories stay.

## Testing

The `default` Molecule scenario converges the role on a systemd container and starts fixture jobs against this repository over HTTPS. It asserts what ran and as whom, job isolation (state directory, credentials, environment, successor chains), directory modes, the timers, the installed runner's contents and ownership, the root-owned `uv` and `rclone`, and `sshd`'s effective configuration. `invalid_input` requires the role to refuse a bad input through the check that names it; the shape of each field is in [`cd_agent_inputs.py`](../../../ansible/filter_plugins/cd_agent_inputs.py), tested by [`test_cd_agent_inputs.py`](../../../ansible/tests/test_cd_agent_inputs.py). Neither runs the toolchain step against this repository's lock, which needs Python 3.14 and PyPI; `tools/tests/cd_agent/` tests it against real `uv`. See [`molecule-testing.md`](../testing/molecule-testing.md).
