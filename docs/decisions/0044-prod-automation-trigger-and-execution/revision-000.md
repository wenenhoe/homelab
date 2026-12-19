---
id: ADR-0044
revision: 0
type: adr
title: Trigger and execution of prod-touching automation
short: CD agent trigger
solution: A self-hosted forge on its own VM pulls a mirror of the repository and its scheduler starts each job on a runner that holds only that job's identity
summary: How deploys and rotations that touch prod are triggered and run, without GitHub dispatching a job to a prod-reaching host.
topic: deployment-platform
status: working
relies_on:
  - adr: ADR-0058
    reason: "It sets the CD agent apart from the operator host, so it presupposes which machine the operator host is and what it does."
  - adr: ADR-0053
    reason: "It states that the coding-agent host has no network path to the CD agent, which is the reach boundary ADR 0053 draws."
---

# 0044. Trigger and execution of prod-touching automation

## Problem

How deploys and rotations that touch prod are triggered and run, without GitHub dispatching a job to a prod-reaching host.

## Context

**Why nothing GitHub dispatches may run the work.** The existing pipeline (`pr-checks.yml`, [`pipeline.md`](../../topics/engineering/ci/pipeline.md)) runs on GitHub-hosted runners with no production access, so a compromised workflow costs CI noise. The jobs here are different: they reach OpenBao and `managed_hosts`. A self-hosted GitHub Actions runner gated by `bound_claims` at the OpenBao auth layer looks like the natural fit, until the risk of a public repo shows: a pull request can edit the workflow file to add a `pull_request` trigger, and GitHub's dispatch model auto-runs workflows for any contributor whose earlier pull request was ever approved once. That is a property of the platform's dispatch model, not of who is trusted now, and GitHub's own documentation confirms it. Tighter runner isolation does not fix it: a microVM-backed engine was rejected in its GitHub-dispatched form too, because a deploy job needs real network and SSH access to `managed_hosts`, so the isolation evaporates once the job's purpose is reaching internal infrastructure.

**Why not a webhook-driven engine.** An engine that reacts to a GitHub App webhook subscribed only to `push` and `workflow_dispatch` closes the fork-pull-request vector structurally, since a fork's commits never generate a `push` upstream. It is independently safe, but it needs an inbound endpoint for webhook delivery, narrow and HMAC-authenticated yet inbound, which gives up the zero-inbound-ports goal for job traffic. **Why not OIDC to OpenBao.** A secretless OIDC login needs a token signed by GitHub's issuer, which GitHub issues only to jobs it dispatched. An engine that reacts to relayed events is not GitHub, and trusting a token minted on the box it protects is circular. OpenBao is worth having whatever runs the job, for rotation, audit and no plaintext credential on disk ([ADR 0023 (Cloud credential logic reuse)](../0023-reusing-cloud-credential-logic-with-the-secrets-store/revision-000.md)), but it matters only once a job is running: the question here is what is allowed to make one run.

The lab also wants a self-hosted forge for repositories and container images that are not public. A forge brings a scheduler and runners, which would do what a poller, timers and units do.

This record keeps those conclusions and decides what starts and runs a job.

The jobs are the ones [`cd-agent.md`](../../projects/cd-agent.md) lists: deploy (`deploy.yaml` against `managed_hosts`), maintenance (`maintenance.yaml` against `patched_hosts`), the rotation and freshness jobs of [ADR 0023 (Cloud credential logic reuse)](../0023-reusing-cloud-credential-logic-with-the-secrets-store/revision-000.md), and the OpenBao snapshot push ([ADR 0111 (Secrets store recovery)](../0111-recovering-the-secrets-store-from-total-loss/revision-000.md)). Each is one `ansible-playbook` or `tools/` invocation. None needs an operator: `ansible/ansible.cfg` sets `become_ask_pass = False`, and the only `pause` in the roles' tasks is in `restore`, which is not a CD job.

**What a forge does not do for it.** A commit is recorded as deployed only after its run succeeds, so a failed commit is retried on every poll. A push-triggered forge workflow that fails stays failed until it is re-run, so the record of the last good commit and the decision to retry stay repo code under `tools/` with unit tests ([ADR 0064 (CI and doc check code)](../0064-where-the-code-behind-ci-and-documentation-checks-lives/revision-000.md)), not workflow shell.

**What isolation buys.** A job exists to reach `managed_hosts`, OpenBao, and the cloud credentials, and the code it runs is `main`'s. A sandbox stops mattering once the job's purpose is reaching internal infrastructure. What bounds this path is who can change `main` ([ADR 0050 (Agent changes to production)](../0050-agent-authored-changes-reaching-production/revision-000.md)), what each job's identity can read ([ADR 0020 revision 1 (Automation identity scope)](../0020-automation-identity-and-access-scope/revision-001.md)), and which direction trust runs toward hosts that run untrusted code ([ADR 0054 (Untrusted host management)](../0054-managing-an-untrusted-host-from-the-cd-agent/revision-000.md)).

**What the forge adds to the boundary.** A pull mirror is an outbound fetch, so it adds no inbound path from GitHub and no webhook. It adds a copy that the forge holds: pushes to it can be refused, but anyone with the forge host, its volume or its database can change the stored commits, and the workflow files come from the same copy, so an altered mirror also alters what a job runs. Only a signature, or a fetch from GitHub made outside what the mirror holds, checks the content independently of the forge. A forge with one account and a mirror has no fork, no outside pull request and no approved-once contributor, so the dispatch hole above does not exist there. It reopens with a second account, or a runner registered to a repository that takes pushes. A runner registered to one repository runs only that repository's workflows.

**What a scratch instance showed.** Forgejo 17.0.3 with runner 12.13.3 on one machine, the runner's host executor, a mirror whose source was another repository on the same instance behind a throwaway `https` proxy; each check ran once, from a script that was not kept. A mirror takes `https` sources only. Actions is off on a new mirror and, once enabled, a sync runs the mirror's `push` workflows. `schedule` runs on a mirror, a `* * * * *` cron ran every two minutes, and a run due during about two and a half minutes of downtime ran once afterwards. `concurrency` with `cancel-in-progress: false` ran two quick pushes one after the other. A host-executor step runs as the runner's OS user in an empty directory, and `git clone` in a `run:` step works. Two runner daemons ran as two OS users with different labels, each taking only its own label's job. `POST /repos/{owner}/{repo}/mirror-sync` answered 200 for a `write:repository` token and refused every other single scope tried. The documentation was read by a chat session through a summarising tool, so each line the build rests on is checked against its page first.

**What a second scratch run showed.** Forgejo 17.0.3 and runner 12.13.3, the binaries the maintainer downloaded (their sha256 matched the release's checksum files; the signatures were not checked in the session), on one cloud-session machine: sqlite, the host executor, a test CA made with `openssl`, two runners as two OS users labelled `a` and `b`, and a mirror whose source was another repository on the same instance, so the fetch from GitHub is not in any time below.

- **`needs` after a failure.** A successor with `needs` alone got no task after its predecessor failed. With `if: ${{ always() }}`, or `if: ${{ failure() }}`, it ran on its own label's runner as that runner's OS user, in its own home directory, with `needs.<predecessor>.result` equal to `failure` and an environment variable set in the predecessor's job absent. Two full runs gave the same result. This settled the first assumption here and the one of [ADR 0074 (Job chaining)](../0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md).
- **`uses:`.** Under the default `DEFAULT_ACTIONS_URL` and three other values (empty, `self`, an unreachable address) the forge accepted a workflow with `uses:` and gave each of its jobs a task, and the runner logged `https://data.forgejo.org` for each task. A job with a remote `uses: actions/checkout@v4`, one with `uses: docker://alpine:3` and one with `uses: ./nonexistent` each failed at that step, and a job of `run:` steps only succeeded. The machine could not reach `data.forgejo.org` and no reachable host was compared, so the failures show neither a refusal nor a fetch. Each setting was tried once. Job-level `uses:`, `container:` and `services:` were not tried. No setting refused a workflow, so the Decision holds them to `run:` steps with a check.
- **The registry.** `GET /v2/` answered 401 with `Bearer realm="<ROOT_URL>/v2/token"`, built from the root URL, on a loopback name and on a non-loopback address. A push and a pull worked through the loopback name, which Docker treats as an insecure registry, so they show nothing about trust in the CA. Over the non-loopback address Docker's login was reset, because the machine's Docker daemon reaches registries through its session proxy. A pull that trusts, and one that does not trust, the CA was not run, nor was step-ca used.
- **The schedule.** `* * * * *` on the mirror started a run every two minutes: 21 runs over 40 minutes, each 24 to 26 s after a whole minute. In a second instance, with the mirror cron below set to every minute, 9 runs over 13 minutes began 46 to 48 s after a whole minute and were 58 to 122 s apart.
- **The mirror.** With a mirror interval of 1 minute (`[mirror]` `MIN_INTERVAL` and `DEFAULT_INTERVAL` set to `1m`), syncs came every 10 minutes, at 10:13:26, 10:23:26, 10:33:26 and 10:43:26 UTC. Of 12 pushes, timed from the push until the mirror showed a run for its commit and given up on at 200 s, four were seen, after 124, 63, 76 and 104 s, and eight were not seen within 200 s. With `[cron.update_mirrors]` `SCHEDULE` set to `@every 1m`, 8 of 8 pushes were seen, after 27, 28, 57, 97, 104, 108, 109 and 111 s. One instance each, not repeated.

**What a third scratch run showed.** The same versions on one cloud-session machine, each check run once.

- **A check before a job.** The runner has no hook that runs before a job: `generate-config` lists none. `forgejo-runner one-job --handle <handle>` runs exactly one named job. The forge lists each waiting job with its handle (`GET /repos/{owner}/{repo}/actions/runners/jobs?labels=…`) and, for its run, a `commit_sha` and a `workflow_id`. A stand-in wrapper read each waiting job's workflow file at the run's commit, started the runner only for a file with no `uses:`, `container:` or `services:` line, and otherwise cancelled the run (`POST …/actions/runs/{id}/cancel`). With no check, a full-URL `uses:` and `uses: actions/checkout@v4`, with `DEFAULT_ACTIONS_URL` set to a stand-in host, each made the runner request that host (`info/refs?service=git-upload-pack`). With the check, both runs were cancelled before a runner started them, the host received no request, and a `run:`-only job ran. A runner daemon takes any waiting job with no check, so a runner that holds credentials runs a job only through such a wrapper. The stand-in was a `grep`, not the repo's check, and used the host executor. A firewall rule on the runner's OS user that limits what it can reach was not tried. This settled the first of the `uses:` assumptions here.
- **A mirror of GitHub.** A mirror of the public repository at a one-minute interval, with the mirror-update cron at every minute and the fetch going through this machine's proxy: the first clone took 1.7 s, and syncs came 1 to 2 minutes apart (three over five minutes). No push to GitHub was made, so the delay from a push to the mirror is not measured.

**What the catalog's backup agent does not give the forge as it stands.** [`backup_agent`](../../topics/disaster-recovery/backup.md) is deployed by `deploy.yaml` to `managed_hosts`, the forge is in none and no deploy play may target it, so the agent never reaches it. The agent archives the named volumes of apps in `app_catalog` each night, whole and with no delta, under the catalog's retention, to a path-scoped identity on `storage`; the cloud relay then caps what one run copies for one app at 32M for R2 and B2 and 4G for OCI ([`cloud-sync.md`](../../topics/disaster-recovery/cloud-sync.md#transfer-cap)). Repositories, a database, a configuration that holds the forge's own secrets and registry blobs are one app whose size is not recorded, and a blob store is the case the caps and a nightly full copy were not sized for. The mirror of the public repository is a copy of what GitHub holds and is not what is lost.

**What the node holds for it.** The open node-capacity exploration adds the VM to the node's memory and shows that by allocation it does not fit beside VM 401 at the top of the ranges, and that the planned set fits only at the low end of them, with the coding-agent host off the node. The forge's size is not measured.

**Threat model.** The adversary can write to `main`, through the maintainer's GitHub account or push credential, or controls a managed host or the coding-agent host, or now holds the forge host, its volume, its database or its admin account. The asset is every credential the runners hold. The attack paths are a commit on `main` the maintainer did not make, a change to the mirror that `main` never had, one job's code reading another job's credentials, and data from an untrusted host reaching a job that holds production credentials.

## Decision

This diagram shows the CD forge's connections and how a job starts and runs as this revision decides it, not what runs now.

```mermaid
flowchart LR
    OP[Operator host] -->|"sshd, from its address alone: provisioning and break-glass"| CF
    LP[Laptop and operator host] -->|HTTPS| CF
    subgraph CF[CD forge VM]
        FG["Forge: mirror, scheduler, registry"] --> RN["One runner and OS user per job identity, sandboxed"]
        RN --> W["run: steps from the mirror's workflow"]
    end
    CF -->|"pull mirror of origin/main, outbound HTTPS"| GH[GitHub]
    CF -->|SSH| MH[Managed hosts]
    CF -->|API| OB[OpenBao]
    CF -->|API| CL[Cloud providers]
    CF --> TG[Telegram]
    IM[Zones that pull images] -->|"registry over TLS"| CF
```

- **Host.** A dedicated VM on the management VLAN, the CD forge, with a fixed address and a VMID in the range the CD agent's VM would take. It is in none of `managed_hosts`, `app_hosts` or `patched_hosts` and is not the operator host ([ADR 0058 (Operator work host)](../0058-where-operator-work-runs/revision-000.md)). The coding-agent host has no network path to it ([ADR 0053 (Coding-agent network reach)](../0053-network-reach-of-the-coding-agent-host/revision-000.md)). One VM runs the forge and the runners; the `cd_agent` role is replaced by the forge's, not added to. A forge on a shared app host is not an option, since that host would hold the jobs' credentials.
- **Listeners.** `sshd`, accepted from the operator host's address alone, for provisioning and break-glass; the forge's HTTPS listener, for the laptop, the operator host and the registry. No other port, and nothing GitHub sends reaches either.
- **Mirror.** The forge holds one account and a pull mirror of the public repository's default branch, fetched anonymously. Actions is enabled on the mirror when it is provisioned. A sync starts by the mirror's own interval or by a timer that calls the sync API as a user whose token has `write:repository` and which owns only what it needs. With the interval, the forge's mirror-update cron (`[cron.update_mirrors] SCHEDULE`) is set to every minute, since its default of ten minutes is the whole of the delay accepted below.
- **Trigger.** The deploy workflow runs on a push to the mirror, and the others on a `schedule` in their workflow. A job starts within ten minutes of a push to `main` and of its scheduled time; the maintainer set that bound. Retry of a failed commit is the repo code under `tools/` above.
- **Execution.** A workflow has `run:` steps only, and a check in the repo's tested code under `tools/` fails one that has any `uses:` (a step's remote action, `docker://` image or local `./` path, or a job's reusable workflow) or a `container:` or `services:` image. The forge has no setting that refuses `uses:`, so the check keeps an unqualified `uses:` from pulling code from the forge's default actions host onto a runner that holds credentials, and a workflow fetches nothing from outside the mirror. The check runs on the forge before each job's steps, from code the operator host installed and not from the workflow it checks, and a job whose workflow fails it does not run. A job runs on the runner host executor and checks out the exact commit with `git clone` in a step. `concurrency` with `cancel-in-progress: false` replaces the lock, and `needs` chains jobs ([ADR 0074 (Job chaining)](../0074-following-one-automation-job-with-another-under-a-different-identity/revision-000.md)).
- **Identity per job.** Each job identity has its own runner process, its own unprivileged OS user, a sandboxed systemd unit, and a label only that runner takes. Each runner is registered to the one repository, and its credentials (OpenBao AppRole `secret_id`, SSH key) are readable only by its user. [ADR 0020 revision 1 (Automation identity scope)](../0020-automation-identity-and-access-scope/revision-001.md) separates its AppRoles by policy alone; this adds an operating-system boundary under that policy. The management job that [ADR 0054 (Untrusted host management)](../0054-managing-an-untrusted-host-from-the-cd-agent/revision-000.md) requires is one more such runner.
- **Commits.** A job runs the commit and the workflow the mirror holds, and no signature is verified. The boundary is who can push to `main` on GitHub (the push credential held only on the maintainer's laptop, [ADR 0056 (Workstation credentials)](../0056-credentials-held-by-the-maintainer-workstation/revision-000.md)) and also the forge: its host, volume, database and admin account are part of the path to production credentials, and are patched and held to the standard of the hosts that hold them.
- **Self-protection.** The CD forge never provisions itself and no deploy play targets it. The operator host applies its configuration, and the provisioning playbook refuses to run when the machine it runs on is the CD forge, comparing machine identity rather than hostname or address.
- **Shared services.** A certificate from step-ca, a name in BIND9, a heartbeat for each job ([ADR 0072 (Job heartbeats)](../0072-detecting-scheduled-jobs-that-stop-running/revision-000.md)) pushed by a step on success only, and a backup that makes the forge a host of the catalog's backup pipeline: its private repositories, database, configuration and registry blobs are archived, encrypted, signed and relayed as every backed-up app's are, to `storage` and the cloud targets, and restored with the same tooling. The pipeline's roles are applied to the forge from the operator host, since no deploy play targets it, and `storage` gives the forge an identity scoped to its own prefix. The mirror is not backed up. Which cloud targets take it, its transfer cap and its retention are set once a dump has been measured. Each flow, from the laptop and operator host to the forge, from the zones that pull images to the registry, from the forge to GitHub, and from the runners to the managed hosts, OpenBao and the cloud APIs, is declared in `flows.yaml` with a deny control from the zones that must not reach it.

## Alternatives considered

The maintainer chose the forge on its own VM from the options an exploration weighed. The others lost on these costs.

- **Keep the CD agent as built, with the forge a separate system.** Nothing reopens, and GitHub stays the trust root. It leaves two systems that both schedule and run work on the node, and a VM on a node already over its allocation.
- **The forge as scheduler only.** A workflow is a stub that runs a root-owned wrapper installed by the operator host, which fetches GitHub itself, so GitHub stays the trust root and no mirror is needed. It removes only the timers, unit templates and chain filter, which is the smaller part of what a forge would replace: the runner, its tests and the `tools/` logic stay, and the forge's workflows only start jobs the operator host defined.
- **The same, with the runner checking a signature.** Each run verifies that the commit is signed by a key the operator host installed, so a changed mirror cannot run, and GitHub's account is the boundary again. It needs a signing key on the laptop, which [ADR 0056 (Workstation credentials)](../0056-credentials-held-by-the-maintainer-workstation/revision-000.md) does not list, so it revises that decision as well as this one.
- **A poller driving `preloop` microVMs.** The jobs gain no containment that matters (see Context). `smolvm`, its microVM layer, [requires `/dev/kvm`](https://github.com/smol-machines/smolvm), which a Proxmox guest has only with nested virtualization. `preloop`'s [CLI reference](https://github.com/preloopdev/preloop/blob/main/docs/cli_reference.md) puts the official golden image at about 60 GB on disk and defaults each runner to 8 vCPUs, and `preloop run` starts a resident engine with its own state and secret store beside the OpenBao AppRoles. It is a pre-1.0 project (v0.33.x releases) whose control plane is source-available under FSL-1.1-MIT, and the same reference does not say how `schedule` or `workflow_dispatch` behave. The one benefit left, a shared workflow format with CI, carries no weight, since `pr-checks.yml` runs on GitHub-hosted runners. That design also re-ran the repo's pre-push CI on the agent host, which runs unmerged code on a host that holds production credentials.
- **A self-hosted GitHub Actions runner, or an engine reacting to a webhook.** Rejected for the dispatch and inbound-endpoint reasons in Context.
- **A dump the forge pushes to the cloud on its own.** The OpenBao snapshot's shape ([ADR 0111 (Secrets store recovery)](../0111-recovering-the-secrets-store-from-total-loss/revision-000.md)): its own buckets and a write credential that cannot delete. It needs no change to the pipeline's roles, but it has no copy on `storage`, no signature, no Object Lock and no `restore_all.py`, and two more buckets and credentials by hand. Not chosen: the maintainer preferred the one pipeline and one restore path.
- **A Proxmox dump of the VM.** Cheapest, and restores the machine whole. It is not in the repository, copies every runner's credentials and keys onto the node in plaintext, leaves nothing off the node unless it is copied, and the node's dump volume is sized for one rebuild's dump at a time ([`rebuild-tools.md`](../../topics/disaster-recovery/rebuild-tools.md#dump-storage)).
- **One runner and one user for every job.** The rotation job's credentials, which include master-tier cloud credentials, would be readable by the deploy job, whose code reaches every managed host. Rejected: it discards the separation [ADR 0020 revision 1 (Automation identity scope)](../0020-automation-identity-and-access-scope/revision-001.md) draws between them.

## Assumptions

- **Claim:** The registry can be served over TLS from step-ca, with the Bearer realm built from the forge's root URL reachable and trusted by every zone that pulls.
  **Breaks if wrong:** the flow from lower-trust zones into the management zone needs another path, or the registry moves off the forge.
  **Checked by:** a pull from each zone over TLS on a scratch instance.
- **Claim:** A fetch from GitHub adds no more than a few minutes to a sync, so a push to `main` starts the deploy job within the ten minutes the Trigger bullet accepts.
  **Breaks if wrong:** the deploy job starts later than ten minutes after a push, and the sync timer replaces the interval or the bound moves.
  **Checked by:** a mirror of the public repository on a scratch forge, with the mirror-update cron at every minute, timed from a real push to `main`: the first clone and the sync cadence are measured above, and the push is not.
- **Claim:** The VM, with the forge, one runner for each job identity and disk for registry blobs, fits the node, and the forge's backup, as a host of the catalog's pipeline, holds its data within the relay's caps and the free allowances, with a retention suited to a dump of its size.
  **Breaks if wrong:** the VM does not fit beside the other hosts, or a dump is larger than a cap or an allowance and a run fails or is billed, or a forge failure loses private repositories and images.
  **Checked by:** a measured run on the node ([`node-checks.md`](../../topics/infra/node-checks.md#a-measured-memory-run)) against the memory the other planned hosts take, a dump measured on the forge to set the targets, caps and retention, and a restore of the backup into a scratch host ([`cd-agent.md`](../../projects/cd-agent.md#stage-5--the-host)).

## Consequences

- Jobs run with the authority of whoever can push to `main` and whoever can alter the forge's mirror. A compromised GitHub account, push credential or forge host reaches every host the runners reach. This residual risk is accepted; [ADR 0050 (Agent changes to production)](../0050-agent-authored-changes-reaching-production/revision-000.md)'s review step and the laptop's credential limits shrink the first, and the forge's patching and access the second.
- The forge's patch releases follow severity on no fixed schedule, on a host that holds production credentials.
- Per-user separation and unit sandboxing protect against a compromised job process, not against root on the forge host, which can read every runner's credentials.
- A sealed OpenBao makes every job that reads it fail and alert until it is unsealed by hand ([ADR 0018 (Secrets store unsealing)](../0018-unsealing-the-secrets-store-after-restart/revision-000.md)).
- When the forge is down the unattended jobs stop, and heartbeats say so. The operator host can still run `ansible-playbook` by hand.
- A stopped scheduler is the failure a failure hook cannot report, so each job also sends a heartbeat as [ADR 0072 (Job heartbeats)](../0072-detecting-scheduled-jobs-that-stop-running/revision-000.md) defines.
- The AppRoles' CIDR bind ([ADR 0020 revision 1 (Automation identity scope)](../0020-automation-identity-and-access-scope/revision-001.md)) holds, since jobs run on the CD forge itself and every login arrives from its fixed address.
- Schedules, token lifetime, how much of `tools/cd_agent/` remains, and the VM's sizing are project decisions.
- The private repositories get one runner design, not a second job type.

## Invariants

- Nothing GitHub sends can start a job: the mirror is fetched outbound, and there is no webhook, no GitHub-dispatched workflow and no runner registered with GitHub.
- The forge has one account, and its mirror takes no push.
- A job runs only the tree of a commit the mirror fetched from `origin/main`: never a branch, a fork, a pull request, or an edited working tree.
- No workflow step fetches code from outside the mirror.
- No job's runner can read another job's credentials, and a runner is registered to one repository.
- The CD forge holds no credential that can write to the GitHub remote.
- The CD forge never provisions itself.

## Non-goals

- What each AppRole may read ([ADR 0020 revision 1 (Automation identity scope)](../0020-automation-identity-and-access-scope/revision-001.md)).
- How a runner's first credential arrives ([ADR 0047 (First-credential bootstrap)](../0047-first-credential-bootstrap-for-automated-processes/revision-000.md)).
- The host's OS hardening baseline ([ADR 0043 (Host hardening baseline)](../0043-host-os-hardening-baseline/revision-000.md)), which it inherits.
- Tofu and break-glass access ([ADR 0058 (Operator work host)](../0058-where-operator-work-runs/revision-000.md)).
- Splitting the shared SSH key, which [ADR 0075 (Job SSH identity)](../0075-giving-an-automation-job-its-own-ssh-identity/revision-000.md) decides.
- Verifying commit signatures (see Alternatives considered).
- What else the forge hosts for private repositories and images.

## Validation

A probe from another host lists the forge VM's listening ports and fails on any beyond `sshd` and the forge's HTTPS port, and confirms `sshd` refuses every address but the operator host's. The role's Molecule verify checks that each runner's credential files are readable only by its user. Unit tests for the decide and record step assert that a commit is recorded as deployed only after its run succeeds. A check fails a workflow that has an unqualified `uses:`.

## Reconsideration triggers

- A second account is added to the forge, or a runner is registered to a repository that takes pushes: the dispatch hole reopens, so revisit signed-commit verification.
- The forge's patch cadence on a host that holds production credentials proves harder to keep than the second VM it saves.
- A job must start within a minute of its time, or sooner after a push than the mirror allows.
- A job needs to run code or input that is not `main`'s: revisit an isolating execution engine (see Alternatives considered).
- The residual risk of a changed mirror is judged unacceptable: revisit the signed variant.
