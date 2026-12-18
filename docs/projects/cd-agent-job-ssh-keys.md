---
id: PROJ-cd-agent-job-ssh-keys
title: CD Agent Chained Jobs, Rotation and Job SSH Keys
type: project
status: not-started
plan: draft
blocked: false
summary: Chained jobs on the CD forge, the monthly leaf-credential rotation that uses them, and the per-job SSH key that its redeploy needs.
decision: ADR-0074/0
also_implements: [ADR-0075/0]
super_project: pull-based-cd
allowed_paths:
  - ansible/roles/cd_agent/**
  - ansible/filter_plugins/cd_agent_chain.py
  - ansible/inventory/inventory.yaml
  - ansible/inventory/group_vars/cd_agent.yaml
  - ansible/inventory/host_vars/storage.yaml
  - ansible/roles/cloud_sync/**
  - ansible/tests/test_cd_agent_*.py
  - docs/topics/deploy/cd-agent-host.md
  - docs/topics/secrets/cloud-credentials/rotation.md
  - docs/topics/security/cloud-credentials/rotation.md
---

# CD Agent Chained Jobs, Rotation and Job SSH Keys

Carries out [ADR 0074 (Job chaining)](../decisions/0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md): one CD forge job starting another that holds different credentials, and the first chain it exists for, a monthly leaf-credential rotation followed by a redeploy of `storage`. It also carries out [ADR 0075 (Job SSH identity)](../decisions/0075-giving-an-automation-job-its-own-ssh-identity/revision-000.md): a job that reaches hosts holds its own key instead of the shared infrastructure key, which `redeploy-storage` needs. It is staged because the chaining mechanism lands with the forge's workflows first, the jobs that use it wait on credentials another project delivers, and the key is generated before `storage` authorizes it.

## Scope

In: chaining between jobs with `needs`, and the check on the workflows that guards it; the rotation job and `redeploy-storage` as workflows; a native `rclone` on the CD forge; key generation by the forge's role, the inventory reading a job's key, and authorizing the public half on `storage` for `redeploy-storage`.

Not in: the AppRoles and their delivery ([`cd-agent.md`](cd-agent.md)); rotating the three rotation-tier credentials, which stays human-attended; failure alerts ([ADR 0072 (Job heartbeats)](../decisions/0072-detecting-scheduled-jobs-that-stop-running/revision-000.md)); moving `deploy` off the shared key; an SSH certificate authority.

## Decision

Implements [ADR 0074 (Job chaining)](../decisions/0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md), `working`: chains are now `needs` between runners on the forge of [ADR 0044 (CD agent trigger)](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md), so this project is a draft plan and its stages are read again against both. It also carries out [ADR 0075 (Job SSH identity)](../decisions/0075-giving-an-automation-job-its-own-ssh-identity/revision-000.md), `working` with one open assumption (`storage` sees the agent as `192.168.25.3`), named in `also_implements:`. Stages 3 and 4 do not start before that revision is `approved`, and Stage 3 is where its assumption is checked. Closing this project needs both revisions `accepted`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Chaining with `needs`: a successor that runs on its own runner after its predecessor ends, and the check on the workflows | Not started | A run on the forge starts a successor as its own user after its predecessor ends, after a success and after a failure, and the check refuses a cycle, a successor that is no job, a successor on a label no runner holds, and a successor with `needs` and neither `always()` nor `failure()` |
| 2 | The rotation job and `redeploy-storage`, defined as workflows. A real run waits on Stages 3 and 4 for `redeploy-storage`'s key | Not started | A rotation run replaces the six leaf credentials monthly, and `storage` is running the new write key before its next `cloud_sync`, without a manual deploy |
| 3 | The forge's role generates a job's key, and the inventory reads it. Starts once ADR 0075 is `approved` | Not started | A converge creates the key once, readable only by its job's user, and a job's `ansible_ssh_private_key_file` resolves to it |
| 4 | `storage` authorizes `redeploy-storage`'s public key from the CD forge's address only | Not started | `redeploy-storage` connects to `storage` with its own key, and from nowhere else; ADR 0075 can be `accepted` |

Stage status is `Not started`, `In progress`, or `Done`.

### Stage 2 — rotation and `redeploy-storage`

Rotation covers the six leaf credentials only, as rotate-and-revoke: `create_leaf_keys --rotate both` per provider creates a new key, verifies it over rclone, and only then revokes the old one ([ADR 0023 (Cloud credential logic reuse)](../decisions/0023-reusing-cloud-credential-logic-with-the-secrets-store/revision-000.md)). The three rotation-tier credentials stay human-attended, with the credential expiry check as the prompt: B2's is minted from a master key the code never stores, R2's needs a token minted in the Console first, and OCI's is a hard cutover with no rollback ([`rotation.md`](../topics/security/cloud-credentials/rotation.md)).

`storage` takes the write leaf only when `deploy.yaml` re-renders its `rclone.conf`, and the deploy job acts only on a changed commit, so `redeploy-storage` follows the rotation job. It runs `deploy.yaml --limit storage,localhost` without waiting for a new commit, as its own user. Rotation is scheduled for the 8th at 02:00, so the redeploy finishes before `cloud_sync`'s 06:00 run and clear of the maintenance runs. The host needs a native `rclone` at the version `cloud_sync` uses, since the verification follows production's request sequence.

The rotation job runs `python -m cloud_credentials.rotate_leaf_keys`, which rotates each provider in turn ([`rotation.md`](../topics/security/cloud-credentials/rotation.md#rotation)). The CD forge has a native `rclone` at the version `cloud_sync` runs; without one, verification cannot run, and each run leaves a new, unrevoked key at the provider. Both jobs are workflows the mirror holds, and `redeploy-storage` is a successor of the rotation job. What is left of the stage is a real run, which needs the open items below settled, the forge's role applied, and Stages 3 and 4 done for `redeploy-storage`'s key.

## Acceptance criteria

- [ ] A successor runs as its own user, in its own checkout, after a predecessor that succeeds and after one that fails, verified on the forge.
- [ ] The check on the workflows refuses a cycle, a successor that is no job, and a successor on a label no runner holds, verified by unit tests.
- [ ] The rotation job replaces the six leaf credentials monthly, and `storage` is running the new write key before its next `cloud_sync` without a manual deploy.
- [ ] A converge generates each declared key once and never replaces it, verified in the forge role's Molecule verify.
- [ ] No job's user can read another job's key, verified.
- [ ] `storage` accepts `redeploy-storage`'s key from the CD forge's address and refuses it from another.

## Open items

- ADR 0074 is `approved`. ADR 0075, which this project also implements, is still `working`, so this stays a draft plan, and the stages are read again against both when building starts.
- `allowed_paths` still names the files of the agent built so far, including the chain filter and the `cd_agent` role. The paths of the forge's role are set when building starts.
- Neither job can log in to OpenBao until its credentials are in its credentials directory; delivering them is [`cd-agent.md`](cd-agent.md)'s.
- `redeploy-storage` needs its own runner, user, SSH key and `secret_id`, a second valid `secret_id` of the `cd-agent-deploy` AppRole, delivered like the other jobs'. The SSH key is not among [`cd-agent.md`](cd-agent.md)'s four files, and `ansible/inventory/inventory.yaml` reads the key from `~/.ssh/proxmox_vm_servers`; Stages 3 and 4 give the job its own key.
- Where the public half is recorded for the operator to apply, and how it travels from the CD forge to that record.
- How the job's `known_hosts` entry for `storage` is established, since the runner's unit filesystem is read-only outside its state directory.
- Whether `deploy.yaml`'s `localhost` plays, which are not a connection to `storage`, still use the shared key's path.
- ADR 0075 is `working`. When it is `approved`, read stages 3 and 4 against it before starting them, and change the stage table if it says otherwise.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
