---
id: PROJ-workstation-management
title: Maintainer Workstation
type: project
status: not-started
plan: draft
blocked: false
summary: Take the push credential and the `gh` token off the maintainer's laptop once Gatehouse lands changes, build the break-glass host that lands a series when Gatehouse is down, and keep the credential audit and the no-assistant rule.
decision: ADR-0056/0
super_project: controller-separation
depends_on:
  - project: PROJ-gatehouse
    reason: the laptop's push credential and `gh` token are removed only after a change lands through Gatehouse
---

# Maintainer Workstation

Makes the maintainer's laptop the workstation [ADR 0056 (Workstation credentials)](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md) decides: it holds the operator-host key and the coding-agent host key, and no push credential, while Gatehouse lands every change and a host built for one run lands it when Gatehouse is down. The laptop is not provisioned or converged from the repo, so this project records what it must hold and how that is checked. The plan is a draft until that revision is approved. Retiring VM 401 once the laptop and the operator host can do its work is [`vm-401-retirement.md`](vm-401-retirement.md).

What is already built stays described in [`workstation.md`](../topics/engineering/workstation.md): the WSL2 setup under a memory cap, the credential audit script, and the rule that no desktop assistant with local tool access runs on the laptop. The stages below change those only where the decision does.

## Scope

The break-glass host, the removal of the laptop's push credential and `gh` token, and the audit and topic doc that follow. Not in scope: Gatehouse ([`gatehouse.md`](gatehouse.md)), the hardware-backed key registered on the operator host ([`operator-host.md`](../topics/infra/operator-host.md)), the controller's move ([`operator-host-takeover.md`](operator-host-takeover.md)), retiring VM 401 ([`vm-401-retirement.md`](vm-401-retirement.md)), the laptop's client entry for the coding-agent host ([`coding-agent-access-path.md`](coding-agent-access-path.md)), deleting the AppRole ([`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md)), and Tofu credential custody ([ADR 0048 (Tofu credentials)](../decisions/0048-where-tofu-credentials-live/revision-000.md)).

## Decision

Implements [ADR 0056 (Workstation credentials)](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md), `working`. [`vm-401-retirement.md`](vm-401-retirement.md) also names the revision and closes last, so it accepts it.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The break-glass host: a script that builds a host off the node, runs `land_series` with a token the maintainer approves for the run, and destroys the host | Not started | A series lands on a scratch repository from a host built by the script while Gatehouse is unreachable, the host holds no credential at rest, and it is destroyed afterwards |
| 2 | Land through Gatehouse and remove the laptop's push credential and `gh` token | Not started | A change to this repository lands through Gatehouse, the push credential and the `gh` login are revoked and deleted from the laptop, the audit fails on either, and [`workstation.md`](../topics/engineering/workstation.md) describes the laptop as a client of Gatehouse that holds two keys |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] A change lands through Gatehouse from the laptop, the phone or a tablet, and none of them holds a standing push credential or `gh` token.
- [ ] A series lands from a host built for the run while Gatehouse is down, and the host is destroyed after.
- [ ] No readable infrastructure credential exists on the laptop, and the audit passes.
- [x] No desktop assistant with local tool access runs on the laptop, in Windows or in WSL2.
- [ ] The laptop's required setup and the audit are described in a topic doc.

## Risks

- The laptop is not converged from the repo, so the audit and the no-assistant rule hold only when they are run and kept; nothing enforces them between runs.
- The private security repository does not land through Gatehouse until [ADR 0114 (Remote series landing)](../decisions/0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md) has a profile for it. Stage 2 cannot remove the push credential while that repository still needs one.
- If routine work keeps needing a credential the laptop no longer holds, ADR 0056's reconsideration trigger applies and the reduction is revisited, not worked around.

## Open items

- The docs describe `controller` as a laptop ([`auth.md`](../topics/security/openbao/auth.md)), while VM 401 has run the tooling, so the laptop may already hold copies of these credentials. Inventory what it holds before Stage 2.
- What the maintainer runs from the laptop that calls GitHub, such as requesting a review of a pull request, decides whether any `gh` login stays on it.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
