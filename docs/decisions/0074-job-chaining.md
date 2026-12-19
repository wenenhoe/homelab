---
id: ADR-0074
revision: 0
type: adr
title: Following one automation job with another under a different identity
short: Job chaining
solution: A job may name successor jobs that the forge starts with `needs` when it ends, each on its own runner and user with its own checkout, and carrying no data
summary: How the end of one CD agent job starts a second job that needs credentials the first must not hold.
topic: deployment-platform
status: approved
---

# 0074. Following one automation job with another under a different identity

## Problem

Some work is a consequence of another job's work but needs authority the first job lacks and must not gain. Rotating a leaf cloud credential is the case that exists: the rotation job holds the rotation-tier credentials and no access to managed hosts, and the deploy job reaches managed hosts and no rotation-tier credentials. Something has to run the deploy after a rotation without either identity gaining the other's authority.

## Context

[ADR 0044 (CD agent trigger)](0044-cd-agent-trigger.md) starts the deploy job when the mirror has a commit it has not deployed, and every other job from its own schedule. A rotation changes no commit.

A leaf rotation creates a new key, verifies it, and revokes the old one at once ([`rotation.md`](../topics/security/cloud-credentials/rotation.md)). The write leaf reaches `storage` only when `deploy.yaml` next renders its `rclone.conf`, and `cloud_sync` runs there daily. Until that deploy runs, `storage` holds a key that no longer works.

Leaves rotate independently. A run can rotate and revoke some leaves and then fail on another, so a failed run leaves `storage` stale just as a successful one does, and a run that rotated nothing leaves it correct. A deploy renders from the store's current values and is idempotent, so running one when nothing changed is harmless.

A workflow job can name another with `needs`, and jobs with different labels run on different runners, each as its own OS user ([ADR 0044 (CD agent trigger)](0044-cd-agent-trigger.md)). A job that needs another is skipped when that one fails. On Forgejo 17.0.3 with runner 12.13.3, a successor with `needs` alone got no task after its predecessor failed. With `if: ${{ always() }}`, or `if: ${{ failure() }}`, it ran on the runner of its own label as that runner's OS user, with its own home directory, `needs.<predecessor>.result` equal to `failure`, and an environment variable that the predecessor's job set absent. Two full runs on one machine, with two runners labelled `a` and `b` and the predecessor on `a`, gave the same result.

OpenBao's AppRole API generates a new secret ID on each call and lists them by accessor ([API](https://openbao.org/docs/api/auth/approle/)), so one role holds several independent secret IDs.

The write leaf's redeploy is `deploy.yaml --limit storage,localhost`, confirmed live ([`secrets-rotation.md`](../topics/security/secrets-rotation.md)). The limit confines a run to `storage` and the controller; which OpenBao paths the deploy identity may read is [ADR 0020 revision 1 (Automation identity scope)](0020-automation-identity-scope.next.md)'s.

**Threat model.** The adversary can write to `main`, or controls a managed host or the coding-agent host, as in ADR 0044. The assets are the credentials each job holds. The forge runs the workflow the mirror holds, so a merge to `main` can add a follow-on, but only on a label whose runner the operator registered; the code each runner runs is already `main`'s. If data passed from one job to the next, the first job could steer the second.

## Decision

This diagram shows how one CD forge job starts another as this revision decided it, not what runs now.

```mermaid
flowchart LR
    TM[Schedule or push] -->|starts| A[Job]
    A -->|"ends, with any result: the forge starts the successor; nothing but the fact that it ended passes"| B["Successor job<br/>own runner and unprivileged user, credentials, and its own clean checkout of the mirror's commit"]
    WF["Workflow the mirror holds"] -.->|"holds the chain's edges, as needs"| A
```

- **Chaining.** A job may name successor jobs with `needs` and `if: ${{ always() }}`, since `needs` alone skips a successor whose predecessor failed. When it ends, with any result, the forge starts each of them. A successor is a job under ADR 0044: its own runner and unprivileged user with credentials readable only by that user, and its own clean checkout of the mirror's commit. It never runs the predecessor's tree. A job has a schedule, a predecessor, or both.
- **No data crosses.** The successor learns only that the predecessor ended. No output, environment, file or credential passes. It derives what it needs from OpenBao, the repository and the hosts, which is why every successor must be idempotent.
- **Defined in the workflow.** The chain's edges are `needs` in the workflow the mirror holds. A successor's label names a runner the operator registered, so a commit cannot start a job under an identity that has no runner. A check on the workflow rejects a cycle, a successor that names no job, and a successor that has `needs` but neither `if: ${{ always() }}` nor `if: ${{ failure() }}`, since `needs` alone would skip it after a failure.
- **First use.** The rotation job's successor is `redeploy-storage`, which runs `deploy.yaml --limit storage,localhost` without `--on-change`. It has its own runner, user, SSH key and `secret_id`, a second valid `secret_id` for the `cd-agent-deploy` AppRole, so [ADR 0020 revision 1 (Automation identity scope)](0020-automation-identity-scope.next.md)'s four AppRoles are unchanged.

## Alternatives considered

- **Steps within one job.** A job has one user, so a rotation-then-deploy job would hold the rotation-tier credentials and reach every managed host, which is the pairing ADR 0044 and ADR 0020 keep apart.
- **Chain edges in the operator's inventory, outside the workflow.** A second definition of the jobs beside the workflow files the forge runs, which the mirror holds. The forge's `needs` is the mechanism, and the operator's control is which runners exist.
- **A schedule set after the rotation's.** A rotation's length varies, because verification retries through each provider's key-propagation window. An early deploy renders the old key, a late one leaves `cloud_sync` broken, and a schedule cannot tell whether a rotation ran.
- **The deploy job also acting on a changed credential.** It puts OpenBao reads into the poll and decide step, which holds no credential and fetches anonymously.
- **Following only a successful run.** A failed rotation can still have revoked a key.
- **A person runs the deploy.** That is the manual step this removes.

## Consequences

- Another user, `secret_id` and SSH key to deliver and keep, for a job that runs a few minutes a month.
- A rotation run that fails before changing anything still starts a deploy, which does no harm.
- A successor's failure alerts like any job's, through the mechanism of [ADR 0072 (Job heartbeats)](0072-job-heartbeats.md). A sealed OpenBao fails both jobs.
- A merge to `main` can add a follow-on job under an identity that has a runner. The check on the workflow is what stops one that should not exist.

## Invariants

- A successor never runs its predecessor's tree, credentials, state or environment.
- No data passes between chained jobs.
- A chain names only jobs whose runner label the operator registered, and a check rejects a cycle.
- Chains have no cycles.
- No job's user can read another job's credentials.

## Non-goals

- Steps within one job.
- Passing data between jobs.
- A job that waits for several predecessors.
- Chains across hosts.
- Retrying a successor.

## Validation

- The check on the workflow that rejects a cycle, an unknown successor and a successor with no `always()` or `failure()` is unit-tested.
- A run on a scratch forge asserts that the successor runs as its own user after a success and after a failure, and inherits no environment.

## Reconsideration triggers

- A second chain whose successor needs something its predecessor learned.
- A successor that must not run after a failure.
- A chain of more than two jobs.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | | The first solution. | |
