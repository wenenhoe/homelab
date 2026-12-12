---
id: EXP-cd-agent-on-a-forge
title: "Should the CD agent's poller and units give way to a self-hosted forge's scheduler and runners?"
type: exploration
status: open
summary: "Whether a self-hosted forge, which the lab would run anyway for repositories and images that are not public, can take over what the CD agent's poller, timers and units do, and what that does to the trust root, the retry behaviour and the manual fallback."
topic: deployment-platform
related: [ADR-0044, ADR-0020, ADR-0047, ADR-0056, ADR-0058, ADR-0064, ADR-0072, ADR-0074]
---

# Should the CD agent's poller and units give way to a self-hosted forge's scheduler and runners?

[ADR 0044](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md) rejected a private Gitea or Forgejo as the CD trigger when the lab had no other use for a forge. The lab now wants one for repositories and container images that are not public, so a second system, the CD agent's poller and systemd units, would do what the forge's scheduler and runners can. The question is whether to remove that duplicate, and on what terms. The agent host is not built yet ([`cd-agent.md`](../projects/cd-agent.md) stage 5), so nothing has to be unwound to change it.

## What bears on it

- **What the agent is made of.** The runner and toolchain are 353 lines in `tools/cd_agent/`. The runner, its tests, the unit and timer templates and the chain filter with its test are about 950 lines of roughly 2,750 lines of code, tests and role, and are what a forge's scheduler and runner would replace. The rest stays whichever engine runs the job: [`toolchain.py`](../topics/deploy/cd-agent-runner.md#toolchain), the per-job users and credential directories, the `sshd` restriction, host hardening, the pinned `uv` and `rclone`, the machine-id guard, heartbeats, the AppRoles and the delivery of credentials ([`cd-agent-host.md`](../topics/deploy/cd-agent-host.md)).
- **What the runner does that a workflow does not.** A commit is recorded as deployed only after its run succeeds, so a failed commit is retried on every poll. A push-triggered workflow that fails stays failed until it is re-run. A poll-style workflow would need the same record back, and [ADR 0064](../decisions/0064-where-the-code-behind-ci-and-documentation-checks-lives/revision-000.md) keeps that logic in tested code under `tools/`, not in workflow shell.
- **The trust root.** The agent trusts `origin/main` as GitHub serves it, and the boundary is who can push to it ([ADR 0044](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md), Commits). A pull mirror is an outbound fetch like the agent's own, so it adds no inbound path and no webhook. What it adds is a copy that Forgejo holds: pushes to it can be refused in the UI, but anyone with the host, its volume or its database can change the stored commits. Only a signature, or a fetch from GitHub made outside what the mirror holds, checks the content independently of Forgejo. The workflow files would come from the mirror too, so a mirror that is altered can also alter what a job runs.
- **Mirror timing.** ADR 0044 records a default sync interval of 8 hours and a minimum of 10 minutes, against the agent's poll of a few minutes. A sync can also be started through the API, which needs something to call it.
- **Where it would run.** On its own VM outside `managed_hosts`, applied from the operator host and never a target of the deploy job, as the agent is today. Deploying it from the catalog on a shared app host is not an option here: the host would hold the jobs' credentials. [`node-capacity.md`](node-capacity.md) counts the agent at 2 to 4 GiB against a node already over its allocation, so one VM that is both forge and agent is one VM fewer than a forge beside an agent.
- **What sits on that VM.** The forge's HTTPS listener, which ADR 0044 and the project's acceptance criteria say the agent must not have: only `sshd`, from the operator host. A registry also has to be reachable from the zones whose hosts pull images, which is a new flow from lower-trust zones into the management zone.
- **The manual fallback.** The operator host can still run `ansible-playbook` by hand, as before. [`cd-agent-controller-approle-retirement.md`](../projects/cd-agent-controller-approle-retirement.md) keeps that working after `controller`'s AppRole is gone, by minting short-lived tokens on demand. The unattended jobs (rotation, credential expiry, the snapshot push) are what stop while the forge is down, and heartbeats ([ADR 0072](../decisions/0072-detecting-scheduled-jobs-that-stop-running/revision-000.md)) are what say so.
- **Pull requests and forks.** The hole that made ADR 0044 reject a self-hosted GitHub runner does not exist on a forge with one account and a mirror, which has no forks or outside pull requests. It reopens if a second account is added, or if the runner is registered to a repository that takes pushes.
- **Not checked.** This was written without Forgejo's own documentation, which is not on the fetch list ([`hosted-sessions.md`](../topics/engineering/hosted-sessions.md#fetching-a-page)). Each of these needs a spike on a scratch instance:
  - Does a pull-mirror sync run `push` workflows, and can a mirror repository have Actions enabled at all?
  - Do `schedule` triggers run on a mirror, and does a missed one run after downtime?
  - Does the runner support `concurrency`, to take the place of the lock, and `needs` or `workflow_run`, for [chaining](../decisions/0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md)?
  - Does a host-executor label run steps directly on the VM, and does it give a step an empty workspace, so that a `run:` step with `git` does the checkout and no `uses:` action is needed? A `uses:` step downloads code from another host to run on a runner that holds credentials, so a check would refuse it.
  - Can one runner process be registered per job identity, each under its own user with its own sandboxed unit, and where does each registration token live?
  - What does the registry need in front of it: its own hostname, a body-size limit, and `auth: false` with a reason in a catalog entry if it sat behind Caddy, and the step-ca root on every host that pulls?

## Options

- **Keep the agent as built; the forge is a separate system.** Nothing is reopened. It leaves two systems that both schedule and run work on the node, and the agent's VM stays on a node that is over its allocation.
- **The forge as scheduler only.** A workflow is a stub that runs a root-owned wrapper installed by the operator host, which fetches GitHub itself, as the agent's runner is copied to the host and not fetched. GitHub stays the trust root and the retry record stays. It removes the timers, unit templates and chain filter, and a mirror is not needed. It does not remove the runner, its tests or the `tools/` logic, so the saving is the smaller part of the 950 lines, and the forge's workflows only start jobs the operator host defined.
- **The forge runs mirrored content, on its own VM.** The jobs run the commits and workflows the mirror holds. This removes the most, and it makes the forge as sensitive as the agent: its patching, its volume and its admin account become part of the path to production credentials, and ADR 0044's invariants on listeners and on the fetched commit change. It also gives the private repositories one runner design instead of a second job type.
- **As above, with the runner checking a signature.** Each run verifies that the commit is signed by a key the operator host installed, so a changed mirror cannot run. It restores GitHub's account as the boundary, and it needs a signing key on the laptop, which [ADR 0056](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md) does not list, so it revises that decision as ADR 0044's rejected alternative did.

## A new system

- **Where.** The management VLAN, in the VMID range the agent's VM would take, outside `managed_hosts`, `app_hosts` and `patched_hosts`, provisioned by its own playbook from the operator host with the same machine-id guard. The agent's role is replaced by it, not added to.
- **Flows, as `flows.yaml` entries once the VM has an address.** The laptop and operator host to the forge's HTTPS port; the zones that pull images to the registry; the forge to `github.com` over HTTPS for the mirror; the runners to the managed hosts over SSH and to OpenBao and the cloud APIs, as the agent's jobs do today. Each allow needs a deny control from the zones that must not reach it.
- **Shared services.** A certificate from step-ca, a name in BIND9, a Gatus heartbeat for each job, and a backup. The backup is open: `backup-agent` is a catalog app and the VM would not be one, so the forge's repositories and registry blobs need their own path and retention.
- **Size.** It would take the agent's 2 to 4 GiB in `node-capacity.md` and add the forge, one runner process for each job identity, and disk for registry blobs. None of that has been measured.

## Leaning

Spike the first two checks above before choosing, since mirror-triggered runs decide whether the third option is a design or a hope. If a sync runs workflows and a signing key on the laptop is acceptable, the signed variant removes the duplicate and keeps GitHub as the boundary. If either fails, the scheduler-only option is the one that still removes the timers. What would change this: a second account on the forge, which reopens the dispatch hole; or the forge's patch cadence on a host that holds production credentials proving harder to keep than the second VM it saves.
