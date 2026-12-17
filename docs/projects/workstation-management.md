---
id: PROJ-workstation-management
title: Maintainer Workstation
type: project
status: not-started
plan: draft
blocked: false
summary: Build the break-glass host that lands a series when Gatehouse is down, so the maintainer's laptop holds no push credential or `gh` token.
decision: ADR-0056/0
super_project: controller-separation
---

# Maintainer Workstation

Builds what [ADR 0056 (Workstation credentials)](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md) leaves to build for the maintainer's laptop: the host that lands a series when Gatehouse is down, so nothing has to keep a push credential or a `gh` token on the laptop for that case. The laptop already holds neither. The plan is a draft until that revision is approved. Retiring VM 401 is [`vm-401-retirement.md`](vm-401-retirement.md).

What is already built stays described in [`workstation.md`](../topics/engineering/workstation.md): the WSL2 setup under a memory cap, the credential audit script, and the rule that no desktop assistant with local tool access runs on the laptop. The stage below changes those only where the decision does.

## Scope

The break-glass host and the audit and topic doc that follow it. Not in scope: Gatehouse ([`gatehouse.md`](gatehouse.md)), the hardware-backed key registered on the operator host ([`operator-host.md`](../topics/infra/operator-host.md)), the controller's move ([`operator-host-takeover.md`](operator-host-takeover.md)), retiring VM 401 ([`vm-401-retirement.md`](vm-401-retirement.md)), the laptop's client entry for the coding-agent host ([`coding-agent-access-path.md`](coding-agent-access-path.md)), deleting the AppRole ([`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md)), and Tofu credential custody ([ADR 0048 (Tofu credentials)](../decisions/0048-where-tofu-credentials-live/revision-000.md)).

## Decision

Implements [ADR 0056 (Workstation credentials)](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md), `working`. [`vm-401-retirement.md`](vm-401-retirement.md) also names the revision, and whichever of the two closes last accepts it.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The break-glass host: a script that creates a VM in Google Cloud with credentials that exist only in a temporary directory for the run, runs `land_series` with a token the maintainer approves for the run, and destroys the host | Not started | A series lands on a scratch repository from a host built by the script while Gatehouse is unreachable, the host holds no credential at rest, it is destroyed afterwards, the audit fails on a push credential or a `gh` login on the laptop, and [`workstation.md`](../topics/engineering/workstation.md) describes the laptop as holding two keys and the break-glass host |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] A series lands from a host built for the run while Gatehouse is down, and the host is destroyed after.
- [ ] No readable infrastructure credential exists on the laptop, and the audit passes.
- [x] No desktop assistant with local tool access runs on the laptop, in Windows or in WSL2.
- [ ] The laptop's required setup and the audit are described in a topic doc.

## Risks

- The laptop is not converged from the repo, so the audit and the no-assistant rule hold only when they are run and kept; nothing enforces them between runs.
- If routine work keeps needing a credential the laptop no longer holds, ADR 0056's reconsideration trigger applies and the reduction is revisited, not worked around.

## Open items

- The docs describe `controller` as a laptop ([`auth.md`](../topics/security/openbao/auth.md)), while VM 401 has run the tooling, so the laptop may already hold copies of other infrastructure credentials. Inventory what it holds before the stage.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
