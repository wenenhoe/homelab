---
id: PROJ-vm-401-retirement
title: VM 401 Retirement
type: project
status: not-started
plan: draft
blocked: false
summary: Remove every infrastructure credential from VM 401 and destroy it, once the operator host has taken the controller and landing no longer needs the VM.
decision: ADR-0056/0
super_project: controller-separation
depends_on:
  - project: PROJ-operator-host-takeover
    reason: VM 401's copies are removed only after the controller runs from the operator host
  - project: PROJ-gatehouse
    reason: landing a change has to work without VM 401, through Gatehouse, before VM 401's push credential is revoked and the VM is retired
---

# VM 401 Retirement

Makes the clean cut that [ADR 0056 (Workstation credentials)](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md) describes: after this, VM 401 no longer exists and holds nothing that authenticates to infrastructure or writes to the repository. The plan is a draft until it is confirmed against that revision, now approved. Staged because revoking the credentials and destroying the VM are separate changes, and the destruction follows proof that nothing still needs the VM.

## Scope

Retiring VM 401's copies of the controller credentials and its push credential, and decommissioning the VM. Not in scope: the operator host ([`operator-host.md`](../topics/infra/operator-host.md), [`operator-host-takeover.md`](operator-host-takeover.md)), Gatehouse ([`gatehouse.md`](gatehouse.md)) and landing from a VM ([`landing-from-a-vm.md`](../topics/engineering/landing-from-a-vm.md)), deleting the AppRole ([`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md)), and Tofu credential custody ([ADR 0048 (Tofu credentials)](../decisions/0048-where-tofu-credentials-live/revision-000.md)).

## Decision

Implements [ADR 0056 (Workstation credentials)](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md), `approved`. Landing from a VM, the other half of the revision, is built and described in [`landing-from-a-vm.md`](../topics/engineering/landing-from-a-vm.md), so closing this project accepts the revision.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Retire VM 401's copies: revoke its AppRole secret and its push credential, and delete the file cache, shared SSH key, Tofu and Proxmox credentials, and any OpenBao token | Not started | Each is revoked or deleted, and the PR lists what was checked |
| 2 | Decommission VM 401. Tofu's state is already held by a remote backend ([`state-and-credentials.md`](../topics/infra/tofu/state-and-credentials.md)), so destroying the VM loses none of it | Not started | The VM is destroyed and `vm-provisioning.md` no longer lists a workstation in the 4XX range, and the pass rule on the gateway's untagged LAN that admits VM 401 to its GUI port is removed in the GUI |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] VM 401 is destroyed and every credential it held is revoked or deleted.
- [ ] No standing push credential remains on VM 401, and none was copied to another host.
- [ ] SSH to the operator host needs a token, and both tokens work.

## Risks

- VM 401 is the only place some tooling or state may still live; retire it only after the operator host and Gatehouse have done every operation it did.

## Open items

- Sizing reviewed against ADR 0037 revision 5: kept apart from the work that built landing from a VM. That work was independent, and the retirement follows `operator-host-takeover.md` and `gatehouse.md`.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
