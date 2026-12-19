# Topic docs

What is true on `main` now, one doc per subject, grouped by where you would
be working: a runbook sits with the thing it operates. Other docs link to a
subject's doc rather than repeating it. A group may nest a subfolder, and
[`check_doc_drift.py`](../../tools/doc_scripts/check_doc_drift.py) fails on a
doc this page does not list.

## deploy/

Deploying apps: how the Ansible and Compose pipeline works and how to extend it.

| Doc | Covers |
| :--- | :--- |
| [`controller-setup.md`](deploy/controller-setup.md) | One-time setup of the machine that runs Ansible and the repo's Python tooling, and the directory each command runs from. |
| [`ansible.md`](deploy/ansible.md) | Playbook, role, and inventory reference tables. |
| [`deployment-flow.md`](deploy/deployment-flow.md) | The `deploy.yaml` play sequence, role responsibilities, `app_catalog`. |
| [`apt-signing-keys.md`](deploy/apt-signing-keys.md) | The apt signing keys of Docker's and Tailscale's repositories: how each role checks a downloaded key against a pinned fingerprint, where the pins are, and what to do when a vendor rotates its key. |
| [`docker-daemon.md`](deploy/docker-daemon.md) | `/etc/docker/daemon.json`: the defaults the `docker` role merges in, how it shares the file with `bind9`, and why `live-restore` is off. |
| [`adding-an-app.md`](deploy/adding-an-app.md) | Wiring a new Compose app into the catalog. |
| [`container-hardening.md`](deploy/container-hardening.md) | Choosing the capabilities a container keeps: what each one is for, what its absence looks like, and how to verify a set. |
| [`host-vars.md`](deploy/host-vars.md) | `host_vars/<host>.yaml` field reference. |
| [`volumes.md`](deploy/volumes.md) | Named-volume storage: creation, config seeding. |
| [`volume-maintenance.md`](deploy/volume-maintenance.md) | Ad hoc in-place volume file removal/reset outside `cleanup.yaml`. |
| [`cleanup.md`](deploy/cleanup.md) | Removing stacks orphaned from `compose_apps`. |
| [`cd-agent-host.md`](deploy/cd-agent-host.md) | The `cd_agent` role: per-job users, sandboxed units and timers, and the `sshd` restriction to the operator host. |
| [`cd-agent-runner.md`](deploy/cd-agent-runner.md) | The CD agent's per-job poll, decide and run step: what a run fetches, checks out, runs and records. |

## infra/

Machines and what sits beneath the apps: hosts, network, hypervisor, provisioning.

| Doc | Covers |
| :--- | :--- |
| [`network-boundary-checks.md`](infra/network-boundary-checks.md) | The flow list of expected flows between the zones, the rules its loader enforces and the hook that runs them, and the probe module and runner that try the flows from the canaries. |
| [`scratch-gateway-runs.md`](infra/scratch-gateway-runs.md) | The single command that runs a written spec against a scratch gateway: the spec's keys and steps, what a run checks before it starts, what it leaves behind and what it leaves to `acceptance.sh`. |
| [`node-checks.md`](infra/node-checks.md) | Two checks run by hand: a measured memory run of the node's guests, and the source address `storage` sees for a connection from the management VLAN. |
| [`egress-proxy.md`](infra/egress-proxy.md) | The egress zone (VLAN 45) that holds the filtering forward proxies, the trusted tier's proxy address and the flows that reach it, and how the checks show them. |
| [`operator-host.md`](infra/operator-host.md) | The operator host (VM 252, VLAN 25): its route, the VM's build, the `operator_host` role that locks `sshd` to the two hardware-backed keys, and how it is applied and checked. |
| [`vm-provisioning.md`](infra/vm-provisioning.md) | The scheme OpenTofu-driven Proxmox provisioning rests on (VMID, VLAN, IP and MAC), the Tofu↔Ansible inventory handoff, and how to install and run Tofu. Links to the docs below for what Tofu builds. Build status: the `tofu-vm-provisioning` initiative in [`project-planning.md`](https://wenenhoe.github.io/homelab/project-planning/#super-projects). |
| [`tofu/ubuntu-vms.md`](infra/tofu/ubuntu-vms.md) | The Ubuntu template and VM modules, the prepared cloud image (initramfs, hosts template, timezone) and the scratch Ubuntu VM. |
| [`tofu/opnsense-vm.md`](infra/tofu/opnsense-vm.md) | The OPNsense VM module, its image, the seed disk and the first-boot script that answers the importer. |
| [`tofu/opnsense-gateway.md`](infra/tofu/opnsense-gateway.md) | The Ansible play that writes the gateway's policy, Kea and Unbound configuration through its API. |
| [`tofu/opnsense-scratch-gateway.md`](infra/tofu/opnsense-scratch-gateway.md) | The scratch gateway for developing the play, and the acceptance run that checks what the play leaves behind. |
| [`tofu/state-and-credentials.md`](infra/tofu/state-and-credentials.md) | Where Tofu's state lives (an encrypted R2 bucket), the credentials file, and the Proxmox API token's privileges. |
| [`network-infra.md`](infra/network-infra.md) | The `network_infra`/`patched_hosts` inventory groups: non-app hosts like the Tailscale subnet router, what the router VM looks like, how the `tailscale_node` role configures it, and bringing a new host under management. |
| [`tailnet-policy.md`](infra/tailnet-policy.md) | The tailnet's explicit-grant policy by role: devices, policy sections, DNS, the flows, and how to change the policy or add a grant for a route. |
| [`host-hardening.md`](infra/host-hardening.md) | The `host_hardening` role: its allow-list of `konstruktoid.hardening` areas, what each sets, where `maintenance.yaml` applies it, and how to verify a host. |
| [`qemu-guest-agent.md`](infra/qemu-guest-agent.md) | Installing `qemu-guest-agent` for Proxmox VM integration. |

## services/

Platform services the apps depend on: DNS, ingress, identity, PKI.

| Doc | Covers |
| :--- | :--- |
| [`bind9.md`](services/bind9.md) | Internal DNS zone aggregation and rendering. |
| [`caddy.md`](services/caddy.md) | Custom Caddy build, Caddyfile generation, Tinyauth wiring. |
| [`lldap.md`](services/lldap.md) | LDAPS cert lifecycle via step-ca and a systemd renewal timer; bootstrapping the observer account tinyauth binds as. |
| [`step-ca.md`](services/step-ca.md) | Internal PKI: bootstrap, provisioner claims, requesting a cert. |
| [`wastebin.md`](services/wastebin.md) | Custom wastebin image: adding a static `wget` to a `FROM scratch` base for healthchecks. |

## security/

Keeping the lab secure: how information is classed, the scanning and review that watch the repo, and OpenBao and the credentials around it.

| Doc | Covers |
| :--- | :--- |
| [`policy/data-classification.md`](security/policy/data-classification.md) | The classes of information (public, private, local, secret), the questions that place a kind of information in one, and the rules that follow. |
| [`policy/nist-800-53-alignment.md`](security/policy/nist-800-53-alignment.md) | Selective, narrative NIST SP 800-53 alignment — which existing decisions resemble which control's intent, and how far each goes. Not a compliance artifact. |
| [`policy/security-scanning.md`](security/policy/security-scanning.md) | Trivy Ansible-misconfig and secret scanning: report-only, scheduling, known scanner quirks. |
| [`policy/security-findings.md`](security/policy/security-findings.md) | The private `homelab-security` tracker for code-review findings: what it holds, the contract a writer follows, how findings are triaged, and how this repo may refer to them. |
| [`policy/pr-review.md`](security/policy/pr-review.md) | Asking for a review of a pull request from the private checkout: when a change is worth asking for, the command, what it checks first, and where the output lives, which is a private Issue and nothing in this repo. |
| [`secrets.md`](security/secrets.md) | The `secrets` role, `openbao_utils/bootstrap.py`, rotation. |
| [`secrets-rotation.md`](security/secrets-rotation.md) | Rotating a generated secret, a manual credential, or a cert-backed volume — which mechanism applies and which host(s) each one needs redeployed. |
| [`openbao/deployment.md`](security/openbao/deployment.md) | OpenBao deployment, TLS cert lifecycle, manual init/unseal runbook. |
| [`openbao/auth.md`](security/openbao/auth.md) | `controller`'s AppRole/policy setup and revoking the initial root token. |
| [`openbao/openbao-cd-agent-approles.md`](security/openbao/openbao-cd-agent-approles.md) | The four CIDR-bound AppRoles for `cd_agent` (deploy, rotation, credential expiry, snapshot): their policies, how to create them, and handing over a wrapped `secret_id`. |
| [`openbao/vault-bootstrap.md`](security/openbao/vault-bootstrap.md) | The standing `vault-bootstrap` AppRole for minting new Vault policies/AppRoles, and its emergency-root mechanism. |
| [`openbao/backup-restore.md`](security/openbao/backup-restore.md) | OpenBao's own raft-snapshot backup/restore mechanism and drill runbook. |
| [`openbao/reinit-runbook.md`](security/openbao/reinit-runbook.md) | One-time procedure for discarding and rebuilding OpenBao's raft dataset from scratch (ADR 0025) — distinct from the restore drill. |
| [`openbao/rotation-read-watcher.md`](security/openbao/rotation-read-watcher.md) | ADR 0026's per-read alert on the three rotation credentials: what it watches, installation, and the still-open gap in alerting when the watcher itself stops running. |
| [`cloud-credentials/creation.md`](security/cloud-credentials/creation.md) | The scripts that mint, audit and verify the R2/B2/OCI credentials, and how to run them. |
| [`cloud-credentials/scoping.md`](security/cloud-credentials/scoping.md) | What each provider's master credential can be narrowed to, and what the rotation and leaf credentials are scoped to. |
| [`cloud-credentials/rotation.md`](security/cloud-credentials/rotation.md) | How the leaf and rotation credentials rotate, per provider: the `--rotate` flow, its verification, and rotating the rotation credential itself. |
| [`cloud-credentials/expiry.md`](security/cloud-credentials/expiry.md) | The 90-day credential expiry, the weekly credential expiry check, and the Telegram warning ladder. |

## disaster-recovery/

Backup, offsite copies, and getting data back.

| Doc | Covers |
| :--- | :--- |
| [`backup.md`](disaster-recovery/backup.md) | SeaweedFS target, `backup_agent`, GPG encryption, what is backed up and where it goes. |
| [`backup-threat-model.md`](disaster-recovery/backup-threat-model.md) | The adversary the backup design assumes, the credential-scoping constraints that follow, and the automated coverage for them. |
| [`restore.md`](disaster-recovery/restore.md) | Restoring an app's volume(s) from a backup archive: the runbook. |
| [`rebuild-runbook.md`](disaster-recovery/rebuild-runbook.md) | Rebuilding a Tofu-built host: the cycle and its order, what differs per host, and what is still done by hand. |
| [`rebuild-tools.md`](disaster-recovery/rebuild-tools.md) | The scripts the rebuild runbook calls and what each refuses: `retire_vm.sh`, `bucket_copy.py`, the host and DNS checks, and the dump storage they depend on. |
| [`rebuild-storage.md`](disaster-recovery/rebuild-storage.md) | Rebuilding `storage`, the one host that cannot take the plain cycle: building beside the old VM, copying the bucket, flipping DNS, and moving back. |
| [`exercises.md`](disaster-recovery/exercises.md) | The disaster-recovery exercises: the recovery tiers, each exercise and how often it is run, how each is run, and where it is recorded. |
| [`fire-drill.md`](disaster-recovery/fire-drill.md) | Proving the restore path actually works: automated coverage vs. a real fire drill, and how to run one without touching production. |
| [Coverage table](https://wenenhoe.github.io/homelab/dr-coverage/) | The generated table of every catalog app with its hosts, volumes, routes, backup, service record and recovery tier. |
| [`cloud-sync.md`](disaster-recovery/cloud-sync.md) | Offsite replication to R2/B2/OCI: mechanism, retention, first-use setup. |
| [`operating-modes.md`](disaster-recovery/operating-modes.md) | The four modes the lab runs in (Normal, Away, Dark, Dark+Away): what runs in each, which clocks keep running while the node is off, and the checks on the way in and out. |

## monitoring/

Observability and alerting.

| Doc | Covers |
| :--- | :--- |
| [`beszel.md`](monitoring/beszel.md) | Hub/agent monitoring, KEY/TOKEN bootstrap. |
| [`gatus.md`](monitoring/gatus.md) | Gatus job heartbeats: one declared endpoint and generated token per job, routed into the Telegram topics below. |
| [`telegram-notifications.md`](monitoring/telegram-notifications.md) | Bot/topic scheme shared by Beszel, backups, and cert-renewal alerts. |

## records/

Service records: for each integrated system, what it depends on, holds, exposes, how its failure is noticed, how it is recovered and how it is changed. The catalog's own facts are in the [coverage table](https://wenenhoe.github.io/homelab/dr-coverage/).

| Doc | Covers |
| :--- | :--- |
| [`openbao.md`](records/openbao.md) | The secrets store: what it needs, holds, exposes, how its failure is noticed, and how it is recovered. |
| [`step-ca.md`](records/step-ca.md) | The internal certificate authority. |
| [`lldap.md`](records/lldap.md) | The login directory. |
| [`tinyauth.md`](records/tinyauth.md) | The forward-auth gate in front of the routes. |
| [`seaweedfs.md`](records/seaweedfs.md) | The on-site S3 backup store. |
| [`bind9.md`](records/bind9.md) | The internal DNS primary and secondary. |
| [`beszel-hub.md`](records/beszel-hub.md) | The monitoring hub. |
| [`backup-agent.md`](records/backup-agent.md) | The per-host backup agent. |
| [`beszel-agent.md`](records/beszel-agent.md) | The per-host monitoring agent. |
| [`gatus.md`](records/gatus.md) | The job-heartbeat monitor. |
| [`caddy.md`](records/caddy.md) | The per-host reverse proxy and TLS terminator. |
| [`bentopdf.md`](records/bentopdf.md) | The PDF toolbox. |
| [`cobalt.md`](records/cobalt.md) | The media-download proxy. |
| [`dashy.md`](records/dashy.md) | The service dashboard. |
| [`kms.md`](records/kms.md) | The activation emulator and its console. |
| [`librespeed.md`](records/librespeed.md) | The speed test. |
| [`shlink.md`](records/shlink.md) | The URL shortener and its web client. |
| [`wastebin.md`](records/wastebin.md) | The paste service. |
| [`minecraft.md`](records/minecraft.md) | The game server, map viewer and backup container. |

## documentation/

How the documentation is generated, checked and published.

| Doc | Covers |
| :--- | :--- |
| [`doc-checks.md`](documentation/doc-checks.md) | Index generation, the docs drift check, the moved-file, retired-number and command-block checks, and the Mermaid render check. |
| [`project-checks.md`](documentation/project-checks.md) | The project scope, size, close and start checks, the accepted-records check, the one command that runs them, merge preparation, and the helpers that suggest a scope or a consolidation. |
| [`doc-site.md`](documentation/doc-site.md) | The renderer that turns the generated views into a static site: the rows both outputs are built from, building the site, the anchors, the pinned stylesheet and its integrity attribute, the layout check, and the workflow that deploys it. |
| [`progress-log.md`](documentation/progress-log.md) | The weekly and monthly record of what was merged to `main`, generated daily onto the `progress-log` branch: how to read it, what it decides by rule, how notes survive, and how to rebuild it. |

## testing/

How the repo's code is tested: Molecule scenarios and their fixtures, the shell tests, and mutation testing.

| Doc | Covers |
| :--- | :--- |
| [`ansible-tests.md`](testing/ansible-tests.md) | Which test a change to Ansible code needs (a filter plugin, a static pytest, an argument spec, or a Molecule scenario on the control node or on a platform) and how a test of each kind is written. |
| [`molecule-testing.md`](testing/molecule-testing.md) | Molecule scenario matrix and how to add one. |
| [`molecule-fixtures.md`](testing/molecule-fixtures.md) | How fixtures avoid duplicating prod compose files, `app_catalog` entries, and placeholder shapes; `molecule_helpers`' shared task files and DinD test-container internals. |
| [`molecule-timings.md`](testing/molecule-timings.md) | How the Molecule shard table is kept balanced: the scheduled run that times only the roles whose files changed, the recorded state, and the report that proposes a better table. |
| [`python-tests.md`](testing/python-tests.md) | Which tests the repo's Python needs and what each kind asserts, when a test is redundant, and how coverage and mutation results are read. |
| [`shell-tests.md`](testing/shell-tests.md) | The Bats tests for the repo's shell scripts: where they live, how to run them on the pinned clones, the harness that fails on any tool a test did not stub, and what each file asserts. |
| [`shell-test-pins.md`](testing/shell-test-pins.md) | The Bats runner and libraries the shell tests run on, pinned by commit: the pin file, fetching the clones, and the check that each pinned tag still points at its commit. |
| [`mutation-testing.md`](testing/mutation-testing.md) | When a mutation run is worth making on the credential tooling, how to read a survivor, and why its output stays off public surfaces. |

## engineering/

Working on the repo: conventions, CI, branches, review and dependency updates.

| Doc | Covers |
| :--- | :--- |
| [`reviewing-this-repo.md`](engineering/reviewing-this-repo.md) | A reader's map from each claim the repo makes to the doc that explains it and the test or check that holds it up. |
| [`conventions.md`](engineering/conventions.md) | Naming and structural rules that span more than one component: Ansible vs. Docker/systemd casing, Vault KV paths, systemd unit layout, Telegram topics, Python unit test style, shell test style, and the form of a commit: identity, subject, dates and trailer. |
| [`pre-commit.md`](engineering/pre-commit.md) | The pre-commit hooks and what each checks, which stage runs when, and where each tool's config lives. |
| [`checks-without-docker.md`](engineering/checks-without-docker.md) | Running the checks in an environment with no Docker or no registry access, such as a hosted sandbox or a restricted host: the hooks to skip, linters run by hand, and testing against a private daemon with an imported rootfs. |
| [`hosted-sessions.md`](engineering/hosted-sessions.md) | A Claude Code cloud session: the settings it needs outside the repository, the committed settings and Docker preparation, running Molecule there, and how it differs from CI. |
| [`workstation.md`](engineering/workstation.md) | The maintainer's laptop: the WSL2 setup the repo's checks run in, how to run them there, and the credentials it must not hold. |
| [`landing-from-a-vm.md`](engineering/landing-from-a-vm.md) | `tools/land_from_vm`: landing a series from a VM built for the run, with a GitHub App token the maintainer approves for it, so the laptop holds no push credential. |
| [`vm-lifecycle.md`](engineering/vm-lifecycle.md) | `tools/vm_lifecycle/`: creating a cloud VM for one run, waiting until it answers over ssh, running a command on it and destroying it, with the Google login that leaves no token on disk. |
| [`ci/pipeline.md`](engineering/ci/pipeline.md) | The PR-checks pipeline: where the CI logic lives, the job list, cache warming, and which checks to require before merge. |
| [`ci/change-scoping.md`](engineering/ci/change-scoping.md) | How a change decides which jobs run: the scoped outputs `detect-changes` produces, Molecule watch sets, and the comment-only and formatting-only changes that queue nothing. |
| [`ci/gates.md`](engineering/ci/gates.md) | The regression checks and gates over one kind of change: deploy ordering, secret and app catalog rules, Molecule coverage, compose boot-testing and Dockerfile builds. |
| [`ci/image-tag-check.md`](engineering/ci/image-tag-check.md) | The weekly check that every pinned image tag still exists in its registry. |
| [`ci/release-checksum-check.md`](engineering/ci/release-checksum-check.md) | The check that each pinned release hash is the one its publisher signed, attested or lists, on pull requests and weekly. |
| [`ci/image-provenance-check.md`](engineering/ci/image-provenance-check.md) | The check that each pinned image digest is one its publisher signed or attested, the signer fixed in the repository, on pull requests and weekly. |
| [`ci/licence-check.md`](engineering/ci/licence-check.md) | The check that every pinned dependency's licence is OSI-approved and still the one on record, on pull requests. |
| [`ci/scheduled-jobs.md`](engineering/ci/scheduled-jobs.md) | When each scheduled workflow fires and Trivy scanning. |
| [`ci/renovate.md`](engineering/ci/renovate.md) | How self-hosted Renovate runs, its schedule, and the GitHub App it authenticates as: permissions, key rotation, how `maintenance` is realigned before each run, and checking a run. |
| [`branching.md`](engineering/branching.md) | The three long-lived branches: what each holds, the rulesets that protect them, choosing the branch for a change, promoting `maintenance` or `develop` into `main`, realigning `develop` by hand, and a fix that cannot wait. |
| [`reviewing-renovate-updates.md`](engineering/reviewing-renovate-updates.md) | Reading Renovate's open pull requests into `maintenance` for breaking changes with `tools/renovate_merge`, merging them, and opening the promotion pull request: the summary and its levels, the reviewed-head check, what the merge waits for, and where the tool stops. |
| [`landing-a-series.md`](engineering/landing-a-series.md) | Landing a series of patches on `main` as pull requests with `tools/land_series`, for the maintainer: the `.series` input, the replay and its stop prompt, the kept branches, and the push, wait, confirm and merge of each pull request. |
| [`writing-a-series.md`](engineering/writing-a-series.md) | What an author does before the maintainer lands a change: cutting commits into layers, naming a layer, the stop list, and the plan and the run of `tools/deliver_series`. |
| [`delivering-a-series.md`](engineering/delivering-a-series.md) | What `tools/deliver_series` does, refuses and skips: the checks on the checkout and on each commit's form, the hooks it skips, the handover and the delivery record with the stop hook. |
| [`agent-review.md`](engineering/agent-review.md) | A read-only review by `repo-reader` of the rules no script decides: how to ask for one, the series, Molecule, test and decision record checklists, and the trial that decides whether each stays. |
