---
id: PROJ-network-boundary-checks
title: Network Boundary Checks
type: project
status: building
blocked: false
summary: A flow list, a probe runner and a canary VM per zone that show the firewall allows the declared flows between zones and blocks the rest, shared by the gateway, coding-agent and operator-host projects.
decision: ADR-0094/0
super_project: network-boundary
allowed_paths:
  - tools/network_checks/**
  - tools/tests/network_checks/**
  - .config/.pre-commit-config.yaml
  - docs/topics/infra/network-boundary-checks.md
  - docs/topics/README.md
  - docs/topics/engineering/ci/gates.md
  - .github/detect-changes-filters.yml
  - tofu/canaries.tf
  - tofu/variables.tf
  - tofu/tests/root.tftest.hcl
  - docs/topics/infra/tofu/ubuntu-vms.md
  - docs/topics/infra/tofu/state-and-credentials.md
  - tofu/scratch/opnsense/boundary/**
---

# Network Boundary Checks

Builds the one definition of a canary probe that three projects each promised: the OPNsense gateway project (now closed), [`coding-agent-egress.md`](coding-agent-egress.md) and [`operator-host-takeover.md`](operator-host-takeover.md). It is a project of its own, not a stage of the gateway project, because its flow list and runner are used by all three and outlive any one of them. Its first two stages need no gateway; the later ones need the scratch gateway that [`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md) describes.

## Scope

The flow list and its loader and rule checks, the probe module and runner, the canary VMs, the first flow entries for the existing zones, and the scheduled run with its heartbeat. It removes and renames nothing. Not in scope: the firewall rules and the flows each zone needs ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md#zone-policy), [`coding-agent-network.md`](coding-agent-network.md)), the egress proxy and the flow kind for requests through it ([`egress-trusted-tier.md`](egress-trusted-tier.md), [`coding-agent-egress.md`](coding-agent-egress.md)), and reading `--check --diff` as drift (see Open items).

## Decision

Implements [ADR 0094 (Network boundary checks)](../decisions/0094-showing-the-network-boundary-behaves-as-declared/revision-000.md), `approved`, so this project is `building`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The flow list's schema, loader and rule checks, with a pre-commit hook | Done | The loader refuses a file that breaks each rule of the ADR, with a failing unit test per rule, and the hook runs on the flow list |
| 2 | The probe module and the runner | Done | Against a fake canary each kind passes and fails as expected, a deny whose control fails is reported failed, a probe that cannot run fails the run, and the exit status is zero only if every selected probe passed |
| 3 | A canary VM and the first flows on the scratch gateway: the smoke flows and the existing zones | In progress | The runner against the scratch gateway passes every flow, and removing a rule that an allow flow depends on makes that probe fail |
| 4 | The scheduled run and its heartbeat. Starts once the host that runs it exists | Not started | A passing run pushes the heartbeat, a failing run alerts through `OnFailure=`, and a run that does not happen alerts as a missed heartbeat |

Stage status is `Not started`, `In progress`, or `Done`. Stages 1 and 2 need no VM and start once the revision is `approved`.

### Stage 3 — what remains

The services canary is declared, the flow list holds the first flows, and namespaces on the node stand in for canary VMs on a scratch gateway ([`network-boundary-checks.md`](../topics/infra/network-boundary-checks.md#running-the-checks-against-a-scratch-gateway)); their tests pass against a stand-in router. Left: the runner against a real scratch gateway, passing every flow of the zones it reaches, and failing the one a block rule breaks; and a row in the gateway's policy for each other zone that admits the runner's host to the canary's address on 22 (management, desktops, isolated and experimental).

## Acceptance criteria

- [ ] One flow list in the repo is the only place the expected flows are written for checking, and its rules run as a pre-commit hook.
- [ ] The runner, started from the host that runs the play, tries each flow from a canary in the source zone, and every deny has a control that passed in the same run.
- [ ] The canary-probe criteria of the OPNsense gateway project (Stages 2 and 3, now closed), [`coding-agent-network.md`](coding-agent-network.md) (Stage 2), [`egress-trusted-tier.md`](egress-trusted-tier.md) (Stage 2), [`coding-agent-egress.md`](coding-agent-egress.md) (Stages 2 and 3) and [`operator-host-takeover.md`](operator-host-takeover.md) (Stage 1) are met by this runner.
- [ ] A scheduled run pushes a heartbeat on a pass and alerts on a failure or a missed run.
- [ ] The resulting behavior is described in `docs/topics/infra/network-boundary-checks.md`.

## Agent handoff

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced. It covers the flow list package and its tests, the pre-commit hook, the CI path filter that runs the package's tests and the topic docs, which is what Stages 1 and 2 change, the canary VMs' Tofu file with its variable, test and docs, and the scratch gateway's block rule playbook, which Stage 3 changes. Stage 4 widens it, in a change of its own, once the scheduled run's files exist.
- **Must not change:** the gateway play and its rules ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md)), the zones' decisions, and the existing heartbeat jobs.
- **Relevant files and interfaces:** `tools/utils/app_catalog.py` and `tools/ci/gates/app_catalog_rules.py` (the loader-and-rules-hook pattern to follow), `docs/topics/engineering/ci/gates.md`, `docs/topics/monitoring/gatus.md` and `ansible/roles/gatus_push` (the heartbeat path).
- **Required checks:** `pre-commit run --all-files`, and `uv run pytest` from `tools/`.

## Risks

- The flow list is a third statement of intent beside the gateway play and the topic doc. Only the probes tie it to the play.
- Stage 3 waits on the scratch gateway and Stage 4 on the host that runs the job; that host is the [operator host](../topics/infra/operator-host.md), which the controller moves onto in [`operator-host-takeover.md`](operator-host-takeover.md).
- A canary needs inbound SSH in each zone. A zone whose decision limits inbound flows, such as [ADR 0053 (Coding-agent network reach)](../decisions/0053-network-reach-of-the-coding-agent-host/revision-000.md), may need a revision to admit it.
- A canary per zone adds VMs to a node with limited headroom.

## Open items

- Reading drift on the gateway: [`opnsense-drift-check.md`](opnsense-drift-check.md) owns the question. If the answer is code under `tools/`, it joins this project as a stage or becomes a project of its own, under a decision written once real `--check --diff` output has been kept.
- Whether a pre-merge CI job can boot the pinned pre-installed gateway image under QEMU depends on KVM being available on the runners, which has not been checked. Whether it belongs here, in [`opnsense-drift-check.md`](opnsense-drift-check.md) or in a project of its own is decided after that check.
- Whether a static check ties the gateway play's rule variables to the flow list. It cannot show effective rule order, so it complements the probes. The rules now exist, in the [zone policy](../topics/infra/tofu/opnsense-gateway.md#zone-policy).

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
