---
id: PROJ-cd-agent
title: CD Agent Host and Credentials
type: project
status: de-risking
plan: draft
blocked: false
summary: A dedicated, pull-based automation host that runs the deploy, maintenance, and credential-expiry jobs, with the CIDR-bound AppRoles it logs in with and the delivery and rotation of each job's credentials.
decision: ADR-0044/0
also_implements:
  - ADR-0043/0
  - ADR-0020/1
  - ADR-0022/1
super_project: pull-based-cd
allowed_paths:
  - ansible/roles/cd_agent/**
  - ansible/filter_plugins/cd_agent_chain.py
  - ansible/playbooks/cd-agent.yaml
  - ansible/inventory/inventory.yaml
  - ansible/inventory/group_vars/cd_agent.yaml
  - ansible/inventory/group_vars/all/main.yaml
  - ansible/inventory/group_vars/all/secret_catalog.yaml
  - ansible/molecule-coverage/thresholds.yaml
  - ansible/tests/test_cd_agent_*.py
  - tools/cd_agent/**
  - tools/tests/cd_agent/**
  - tools/cloud_credentials/systemd/**
  - tools/cloud_credentials/rotate_leaf_keys.py
  - tools/tests/cloud_credentials/test_rotate_leaf_keys.py
  - docs/topics/deploy/cd-agent-host.md
  - docs/topics/deploy/cd-agent-runner.md
  - docs/topics/infra/host-hardening.md
  - docs/topics/secrets/cloud-credentials/rotation.md
  - docs/topics/security/cloud-credentials/rotation.md
  - docker/openbao/policies/cd-agent-*.hcl
  - docker/openbao/policies/vault-bootstrap.hcl
  - ansible/roles/secrets/**
  - tools/utils/repo.py
  - docs/decisions/0018-unsealing-the-secrets-store-after-restart/revision-001.md
  - docs/decisions/0028-doc-metadata-and-governance/revision-000.md
  - docs/decisions/0047-first-credential-bootstrap-for-automated-processes/revision-000.md
  - docs/decisions/0050-agent-authored-changes-reaching-production/revision-000.md
  - docs/decisions/0054-managing-an-untrusted-host-from-the-cd-agent/revision-000.md
  - docs/decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md
  - docs/decisions/0058-where-operator-work-runs/revision-000.md
  - docs/decisions/0061-where-automated-code-review-runs-and-what-it-may-write/revision-001.md
  - docs/decisions/0064-where-the-code-behind-ci-and-documentation-checks-lives/revision-000.md
  - docs/decisions/0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md
  - docs/decisions/0076-keeping-what-production-runs-apart-from-work-in-progress/revision-000.md
  - docs/decisions/0080-approved-decisions-resting-on-unfinished-ones/revision-000.md
  - docs/decisions/0102-knowing-what-a-tofu-change-will-do/revision-000.md
  - docs/decisions/0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md
  - docs/decisions/0044-prod-automation-trigger-and-execution/revision-000*.md
  - docs/decisions/README.md
  - docs/topics/security/openbao/backup-restore.md
  - tools/tests/utils/**
  - tools/cloud_credentials/**
  - tools/tests/cloud_credentials/**
  - docs/topics/secrets/openbao-cd-agent-approles.md
  - docs/topics/security/openbao/openbao-cd-agent-approles.md
---

# CD Agent Host and Credentials

Replaces manual `ansible-playbook` deploys and rotation runs with a
dedicated automation host that runs a self-hosted forge: it mirrors the repository, and its scheduler starts each job on a runner that holds only that job's identity. The second half of the
OpenBao+CD-agent migration this repo originally scoped together —
OpenBao itself is done; see ADRs
[0111](../decisions/0111-recovering-the-secrets-store-from-total-loss/revision-000.md) and 0018 through
[0026](../decisions/0026-detecting-reads-of-high-value-secrets/revision-000.md)
and the `security/openbao/` docs for that half.

This is the first of two projects in the `pull-based-cd` initiative; [`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md) retires `controller`'s standing AppRole once the forge runs the jobs. The host and its AppRoles are one project because the host cannot run a job before its credentials are delivered, and the credentials are delivered to a host that exists.

## Scope

The CD forge: a dedicated VM with a fixed IP, running a forge with a pull mirror of the repository and one runner for each job identity, and listening only on `sshd` (from the operator host alone) and the forge's HTTPS port. It runs the jobs that replace manual `ansible-playbook` deploys and rotation runs. Also the four AppRoles `cd-agent-deploy`, `cd-agent-rotation`, `cd-agent-credential-expiry` and `cd-agent-snapshot`, their policies, and their CIDR binding to the VM's address; a command run from the operator host that delivers one job's credential files to the VM; the rotation of a job's `secret_id` using the same command; and the check that the `credential-expiry` job's heartbeat arrives on success only. Not in scope: retiring `controller`'s standing AppRole ([`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md)); what else the forge hosts, such as private repositories and container images.

Not in: the rest of `tools/` beyond the paths in `allowed_paths`; the `tools/` named in this doc means the job entry points, `cd_agent` (to the extent it remains), `cloud_credentials` and `utils`.

## Decision

Implements [ADR 0044 revision 0 (CD agent trigger)](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md), `working`: it now puts the jobs on a self-hosted forge on its own VM. This project is a draft plan until that revision is `approved`, and its stages are read again against it, in particular the host and the role.

It also implements [ADR 0020 revision 001 (Automation identity scope)](../decisions/0020-automation-identity-and-access-scope/revision-001.md), `approved`, and [ADR 0022 revision 1 (Controller TLS trust)](../decisions/0022-controller-trust-in-the-secrets-store-tls/revision-001.md), which are set `accepted` in the pull request that closes the project.

It carries out the `secret_id` handoff of
[ADR 0047 (First-credential bootstrap)](../decisions/0047-first-credential-bootstrap-for-automated-processes/revision-000.md),
`approved`: a response-wrapped value requested through `vault-bootstrap`,
carried on SSH stdin and unwrapped once on the CD forge. The wrapping call
needs the `vault-bootstrap` AppRole's `secret_id`, typed at a hidden prompt,
so the command is run by a person and is not unattended.
[`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md) names that revision, so it stays `approved` when this project closes. How
ADR 0020 revision 1 leaves the rotation cadence to a project is settled in Stage 6.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The forge role and the jobs: the forge and its mirror with Actions enabled, a runner and OS user for each job identity, the workflows, the decide and record step that retries a failed commit, the sync trigger, the check that a workflow has no `uses:`, the inventory group and the provisioning playbook | Not started | The unit tests for the decide and record step pass, the role converges idempotently, each runner's credential files are readable only by its own user in the role's Molecule verify, and a workflow with an unqualified `uses:` fails the check |
| 2 | `cd-agent-deploy` / `cd-agent-rotation` / `cd-agent-credential-expiry` / `cd-agent-snapshot` AppRoles, CIDR-bound | Not started | both roles exist with the policies in ADR 0020 revision 001, each bound to the CD forge's fixed IP |
| 3 | Jobs read their credential where it is delivered | Not started | a runner's unit names its credentials directory, and `tools/` and the `secrets` role log in to OpenBao and resolve `main-domain` from it |
| 4 | Jobs verify OpenBao against a delivered root cert | Not started | `tools/` uses a `step-ca-root.crt` delivered to the credentials directory, and the `secrets` role fails when a delivered copy differs from the root it just fetched |
| 5 | The host: the CD forge VM in VLAN 25 with the role applied, its `flows.yaml` entries, certificate, name and backup, and the `credential-expiry` heartbeat endpoint declared | Not started | The VM runs the role with only `sshd` and the forge's HTTPS port listening, a probe from another host in the VLAN confirms it, the mirror syncs from GitHub, its effective apt configuration passes the checks in `host-hardening.md`, and a restore of the forge's backup is shown |
| 6 | Deliver and rotate a job's credentials | Not started | one command writes a job's `openbao-controller-secret-id`, `openbao-controller-role-id`, `main-domain` and `step-ca-root.crt` into its credentials directory with the owner and modes the job expects; the deploy, maintenance and credential-expiry jobs each log in and run as their own user from a clean checkout of the mirror's commit; and the same command adds a new `secret_id`, confirms a login with it and destroys the old one by its accessor, with no failed job run in between |

Stage status is `Not started`, `In progress`, or `Done`.

### Stage 1 — The forge role and the jobs

Implements [ADR 0044 revision 0 (CD agent trigger)](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md). A dedicated VM with a fixed IP, in none of `managed_hosts`, `app_hosts`, or `patched_hosts`, applied from the operator host and never a target of the deploy job. The role installs the forge with one account and a pull mirror of the repository's default branch, fetched anonymously, with Actions enabled on the mirror. Each job identity has its own runner process, its own unprivileged OS user, a sandboxed unit and a label only that runner takes, and is registered to the one repository. Each job is a workflow in the mirror with `run:` steps only: deploy on a push to the mirror, the others on a `schedule`, with `concurrency` and `cancel-in-progress: false` as the lock. The record of the last commit deployed and the retry of a failed one stay repo code under `tools/` with unit tests ([ADR 0064 (CI and doc check code)](../decisions/0064-where-the-code-behind-ci-and-documentation-checks-lives/revision-000.md)); how much of `tools/cd_agent/` remains is decided here. A sync is started by the mirror's interval or by a timer that calls the sync API as a user whose token has `write:repository` and which owns nothing else. A check fails a workflow that has an unqualified `uses:`. The inventory group and a provisioning playbook apply the role, which refuses to run when the machine it runs on is the CD forge. Chains between jobs are [`cd-agent-job-ssh-keys.md`](cd-agent-job-ssh-keys.md)'s. The `credential-expiry` job replaces the weekly user timer on `controller` (`tools/cloud_credentials/systemd/`), running as a weekly schedule on this always-on host.

### Stage 2 — AppRoles

Four CIDR-bound AppRoles, per the
[decision](../decisions/0020-automation-identity-and-access-scope/revision-001.md):
`cd-agent-deploy` (read on `hosts/*` and `cloud_credentials/leaf/*`,
`create` but not `update` on `hosts/*`), `cd-agent-rotation`
(create/update on both `cloud_credentials/leaf/*` and
`cloud_credentials/rotation/*`, nothing under `hosts/*`) and
`cd-agent-credential-expiry` (read-only on `cloud_credentials/leaf/*`,
`cloud_credentials/rotation/*` and `hosts/all/telegram/*`) and
`cd-agent-snapshot` (read on `sys/storage/raft/snapshot` and six named
snapshot-push leaf paths) — a compromised deploy run shouldn't be able
to reach rotation-tier credentials, the credential expiry check shouldn't be able
to write any, and the snapshot job shouldn't be able to read any other
leaf.

The four policies and the role-creation runbook are in
[`openbao-cd-agent-approles.md`](../topics/security/openbao/openbao-cd-agent-approles.md).
What remains needs the running host: creating the roles with the CD forge's fixed
address, given when its VM is declared, as both CIDR binds. Delivering each job's files, and
the `secret_id` rotation cadence, are Stage 6.

### Stage 3 — Credential location

A CD forge job's clean checkout has no `ansible/files/secrets/`, where the
`secrets` role and `tools/utils/repo.py` read `main-domain` and the
controller AppRole's `role_id` and `secret_id`. `HOMELAB_SECRETS_DIR`, an
absolute path set in the job's runner unit to its credentials directory
(`/etc/cd-agent/credentials/<job>/`), moves that cache; unset, it stays in
the checkout, so operator runs are unchanged. The delivered files keep the
names the readers already use: `main-domain`, `openbao-controller-role-id`
and `openbao-controller-secret-id`. See
[`openbao-cd-agent-approles.md`](../topics/security/openbao/openbao-cd-agent-approles.md).

### Stage 4 — Root cert trust

A job has no SSH key to `security`, so it cannot fetch step-ca's root cert
as [revision 0](../decisions/0022-controller-trust-in-the-secrets-store-tls/revision-000.md)
does. [Revision 1](../decisions/0022-controller-trust-in-the-secrets-store-tls/revision-001.md)
has the root, which is public, delivered to each job's credentials directory
as `step-ca-root.crt`. `cloud_credentials` uses it when it exists, and a run of
the `secrets` role that has both that file and a freshly fetched root fails
when they differ. The project's `also_implements:` names that revision, which
is set `accepted` in the PR that closes the project.

### Stage 5 — The host

The CD forge VM in VLAN 25, VMIDs 250 to 299, next to the operator host, with the role applied and `sshd` accepted from the operator host alone. Its address is fixed when the VM is declared and is what the AppRoles bind to. The `flows.yaml` entries are the laptop and operator host to the forge's HTTPS port, the forge to GitHub for the mirror, and the runners to the managed hosts, OpenBao and the cloud APIs, each with a deny control from the zones that must not reach it. It has a certificate from step-ca, a name in BIND9 and a backup: the forge is a host of the catalog's backup pipeline ([ADR 0044 (CD agent trigger)](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md)), with the pipeline's roles applied from the operator host and not by `deploy.yaml`, an identity on `storage` scoped to its own prefix, and its cloud targets, transfer cap and retention set from a dump measured on the forge. The checks to run on the node are [below](#stage-5-checks-on-the-node). The `credential-expiry` heartbeat endpoint is declared with the host (see Open items).

#### Stage 5 checks on the node

Run by the maintainer once the VM exists, with the results in the private drill record and not here. The memory run and the address `storage` sees are [`node-checks.md`](../topics/infra/node-checks.md). The address a job's key is authorized from is the forge VM's own; it is `192.168.25.3` when the VM takes VMID 253, the one the [scheme](../topics/infra/vm-provisioning.md#vmid--vlan--ip-scheme) reserves, and the inventory, the gateway's default and the AppRole docs all name it.

The restore check proves that the forge's backup returns the repositories and an image whole. Take the forge's backup as [`backup.md`](../topics/disaster-recovery/backup.md#running-a-backup-now) describes and wait for its signature, then restore it into a scratch host by [`fire-drill.md`](../topics/disaster-recovery/fire-drill.md#real-fire-drill), applying the forge's role to the scratch VM from the operator host. The repositories and an image are compared before and after, with a read token the restored database also holds. Run these on the operator host. Set the forge's address, then read the token:

```sh
# the operator host: paste alone; it waits for the forge's URL
read -r -p 'forge URL: ' forge
```

```sh
# the operator host, same shell: paste alone; it waits for a read token, hidden
read -rs -p 'read token: ' tok; echo
```

```sh
# the operator host, same shell: paste once the token is read; the file holds it, not an argument
umask 077; hdr=$(mktemp)
printf 'Authorization: token %s\n' "$tok" > "$hdr"; unset tok
```

```sh
# the operator host, same shell: paste alone; defines the listing and records each repository's head commit
snapshot() {
  FORGE="$forge" HDR="$hdr" python3 - <<'PY'
import json, os, urllib.error, urllib.request
base = os.environ["FORGE"].rstrip("/") + "/api/v1"
name, value = open(os.environ["HDR"]).read().strip().split(": ", 1)
def get(path):
    with urllib.request.urlopen(urllib.request.Request(base + path, headers={name: value})) as r:
        return json.load(r)
page = 1
while True:
    data = get(f"/repos/search?limit=50&page={page}")["data"]
    if not data:
        break
    for repo in data:
        try:
            head = get(f"/repos/{repo['full_name']}/branches/{repo['default_branch']}")["commit"]["id"]
        except urllib.error.HTTPError:
            head = "-"
        print(repo["full_name"], head)
    page += 1
PY
}
snapshot | sort > "$HOME/forge-before.txt"
wc -l < "$HOME/forge-before.txt"
```

```sh
# the operator host, same shell: paste alone; it waits for an image the registry holds, as host/owner/name:tag, already logged in to
read -r -p 'image: ' image
```

```sh
# the operator host, same shell: records the image's digest
docker pull "$image" > /dev/null && docker image inspect --format '{{index .RepoDigests 0}}' "$image" > "$HOME/forge-digest-before.txt"
cat "$HOME/forge-digest-before.txt"
```

After the restore, point `forge` at the scratch forge and compare. The restored database holds the same token, so the file still works:

```sh
# the operator host, same shell: paste alone; it waits for the scratch forge's URL
read -r -p 'scratch forge URL: ' forge
```

```sh
# the operator host, same shell: paste once the scratch forge is up; the image is pulled from the scratch forge, so its name carries that host
snapshot | sort > "$HOME/forge-after.txt"
diff -u "$HOME/forge-before.txt" "$HOME/forge-after.txt" && echo repositories identical
```

```sh
# the operator host, same shell: paste alone; it waits for the image's name on the scratch forge
read -r -p 'scratch image: ' image
```

```sh
# the operator host, same shell
docker pull "$image" > /dev/null && docker image inspect --format '{{index .RepoDigests 0}}' "$image" | sed 's/^[^@]*//' > "$HOME/forge-digest-after.txt"
sed 's/^[^@]*//' "$HOME/forge-digest-before.txt" | diff - "$HOME/forge-digest-after.txt" && echo digest identical
```

Destroy the scratch VM and remove what the check left:

```sh
# the operator host, same shell
rm -f "$hdr" "$HOME"/forge-before.txt "$HOME"/forge-after.txt "$HOME"/forge-digest-before.txt "$HOME"/forge-digest-after.txt
unset hdr forge image
```

The forge's listing and image paths are those of its REST API and registry; confirm them against the documentation of the pinned version before the run, as [ADR 0044](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md) requires of every line the build rests on. When the forge is built, promote this check to a topic doc ([closing checklist](README.md#closing-checklist)).

### Stage 6 — Delivery and rotation

For one job: request a wrapped `secret_id` for its AppRole, send the
wrapping token to the CD forge over SSH stdin, unwrap it there into the job's
`0400` file, and write the other three files, which are not secret, beside
it. A job's second `secret_id`, such as `cd-agent-deploy`'s for
`redeploy-storage` ([ADR 0074 (Job chaining)](../decisions/0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md)),
is the same command for another job's directory. The files and their names
are in
[`openbao-cd-agent-approles.md`](../topics/security/openbao/openbao-cd-agent-approles.md).

An AppRole holds several `secret_id`s at once, so a rotation adds the new one,
confirms a login with it, then destroys the old one by its accessor.
Rotate when the CD forge is rebuilt or re-provisioned, when the operator host's
credentials change, on any suspected exposure, and every 90 days. The
`secret_id` has no expiry of its own, so a missed rotation is not an outage.

## Acceptance criteria

- [ ] Each of the deploy, maintenance, and credential-expiry jobs runs from the mirror's workflow on its own runner, as its own user, from a clean checkout of the commit the mirror holds.
- [ ] A commit counts as deployed only after its run succeeds, and a failed commit is retried, verified by unit tests of the decide and record step.
- [ ] Only `sshd` and the forge's HTTPS port listen, `sshd` refuses every address but the operator host's, and the forge has one account and takes no push to the mirror, verified by a probe from another host in the same VLAN, since a probe from elsewhere can be stopped by OPNsense instead and prove nothing.
- [ ] Each runner's credential files are readable only by its own user, verified in the role's Molecule verify.
- [ ] A runner takes only the jobs of its own label, and a workflow with an unqualified `uses:` fails the check, verified.
- [ ] The role converges idempotently.
- [ ] The host's effective apt configuration passes the checks in [`host-hardening.md`](../topics/infra/host-hardening.md#verifying-a-host); the last project to close that names [ADR 0043 (Host hardening baseline)](../decisions/0043-host-os-hardening-baseline/revision-000.md) sets it `accepted`.
- [ ] The mirror syncs from GitHub, and a push to `main` reaches a job within the latency ADR 0044's assumptions settle, verified.
- [ ] The repositories and registry blobs have a backup, and a restore is shown.
- [ ] All four AppRoles exist with the policies in ADR 0020 revision 001.
- [ ] Each is bound to the CD forge's fixed IP (`secret_id_bound_cidrs` and `token_bound_cidrs`).
- [ ] `cd-agent-deploy` cannot read `cloud_credentials/rotation/*`, verified.
- [ ] `cd-agent-deploy` can create a missing `hosts/*` path and cannot update an existing one, verified.
- [ ] `cd-agent-rotation` can read no `hosts/*` path, verified.
- [ ] `cd-agent-credential-expiry` can read the leaf, rotation and Telegram paths and write none of them, verified.
- [ ] `cd-agent-snapshot` can save a snapshot and read its six named leaf paths, and can read no other leaf path, verified.
- [ ] A job's runner unit sets `HOMELAB_SECRETS_DIR` to its credentials directory, verified.
- [ ] With it set, `tools/` and the `secrets` role log in and resolve `main-domain` from that directory and not from the checkout, and a relative value is refused, verified.
- [ ] With `step-ca-root.crt` in the credentials directory, `cloud_credentials` verifies OpenBao against it and does not fetch from `security`, and a file that is not a certificate is refused, verified.
- [ ] A `secrets` role run that has a delivered copy equal to the fetched root passes, one with a different copy fails naming the file, and one with no copy is unchanged, verified.
- [ ] One command delivers a job's four files, each with the owner and mode the job needs, and a job started afterwards logs in to OpenBao, verified.
- [ ] Each `secret_id` is delivered response-wrapped over stdin and unwrapped once on the CD forge into the job user's `0400` file, the wrapping token never appears in a process argument or a log, and a second unwrap of it fails, verified.
- [ ] A rotation leaves exactly one valid `secret_id` for that job and no failed run, verified.
- [ ] A step-ca root change is covered by re-running delivery for every job, and the deploy-side check then passes, verified.
- [ ] The rotation cadence and its triggers are in a topic doc.
- [ ] The `credential-expiry` job pushes to its Gatus endpoint on success only, so a run that fails, including one that cannot log in to OpenBao, alerts as a missed heartbeat without needing OpenBao to send it, verified on the host.

## Risks

- A wrapping token has a short lifetime, so a delivery that stalls between the wrap and the unwrap has to be repeated.
- A wrong file name or mode breaks a job on its next run, so the command verifies each file before it reports success.
- The forge is a system whose patch releases follow severity, on a host that holds production credentials ([ADR 0044 (CD agent trigger)](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md)).

## Open items

- The assumptions of ADR 0044 are settled in the decision, not here: the registry over TLS, the mirror's latency from GitHub, and the VM's size and backup. This is a draft plan until it is `approved`, and the stages are read again then.
- `allowed_paths` still names the files of the agent built so far (`ansible/roles/cd_agent/**`, `tools/cd_agent/**` and the rest). The paths of the forge's role and playbook are set when building starts.
- The `cd_agent` role, its runner and the topic docs that describe them are built and on `main`, and no host runs them. What happens to them once the forge's role replaces them is decided in Stage 1.
- Token lifetime is a project decision ([ADR 0044 (CD agent trigger)](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md)).
- The VM goes in VLAN 25, VMIDs 250 to 299, next to the operator host, built after VM 401's retirement frees memory. Its memory is not measured: the agent's 2 to 4 GB plus the forge, a runner for each job identity and disk for registry blobs; the open node-capacity exploration has the sums by allocation and [`node-checks.md`](../topics/infra/node-checks.md#a-measured-memory-run) the run that measures it. The coding-agent host keeps no path to it ([ADR 0053 (Coding-agent network reach)](../decisions/0053-network-reach-of-the-coding-agent-host/revision-000.md)). Traffic between two hosts in one VLAN is switched without reaching OPNsense, so the `sshd` source restriction to the operator host is enforced on the VM itself, not at the firewall.
- The OpenBao snapshot push joins the jobs on this host once `cd-agent-snapshot` exists (Stage 2); it needs a native `rclone`, not Docker, which the role installs.
- Each job's heartbeat uses ADR 0072's mechanism, pushed by a step on success only ([ADR 0072 (Job heartbeats)](../decisions/0072-detecting-scheduled-jobs-that-stop-running/revision-000.md)). The `credential-expiry` job's endpoint is not declared, because one nothing pushes to alerts once its interval passes; add it with the host. That edit touches `main.yaml`, the secret catalog and the inventory group's variables, which this project's `allowed_paths` must then name.
- The deploy, maintenance and credential-expiry jobs cannot log in to OpenBao yet; what is missing is delivering each job's credentials, which Stage 6 does. Applying the role before that is settled starts jobs that fail on every run.
- Whether `deploy.yaml`'s `localhost` plays run under the runner unit's sandbox, which makes the filesystem read-only outside the job's state directory, is not confirmed.
- The OpenBao snapshot write keys are rotated by hand with `create_snapshot_write_keys.py --rotate`: the `rotation` job runs `rotate_leaf_keys.py`, which does not include them, and the expiry check only warns. Adding them is a small change to that script and `rotation.md`. The `cd-agent-rotation` policy already grants write on the whole leaf tier, and `snapshot-push.sh` reads the keys from OpenBao on every run, so a rotation needs no redeploy. Do it when the `rotation` job goes live, so its first run exercises it; this project's `allowed_paths`, if it gains any, must then name both files.
- The shared SSH private key across every managed host (and possibly
  the maintainer's laptop) is split per job by
  [`cd-agent-job-ssh-keys.md`](cd-agent-job-ssh-keys.md).
- The `credential-expiry` job's Gatus push token is a file the host needs besides the four credential files. Whether the delivery command also writes it is not decided.
- What reminds the maintainer that a 90-day rotation is due is not decided. The `credential-expiry` job cannot read the `secret_id`'s age, since its policy grants no `auth/approle` capability.
- [ADR 0048 (Tofu credentials)](../decisions/0048-where-tofu-credentials-live/revision-000.md) is revised when the CD forge first applies the OPNsense gateway's play ([`opnsense-drift-check.md`](opnsense-drift-check.md) is the first scheduled apply): the credentials file is then no longer only on the host that runs Tofu, and the snapshot token ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md)) is a fourth credential held beside it.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.

The AppRoles doc, `docs/topics/security/openbao/openbao-cd-agent-approles.md`, keeps the `openbao-` prefix its sibling docs dropped, because this scope names it and a building scope only widens. Rename it to drop the prefix in the pull request that closes this project, and update every link to it.
