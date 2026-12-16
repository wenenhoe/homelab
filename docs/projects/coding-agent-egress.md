---
id: PROJ-coding-agent-egress
title: Untrusted-Tier Egress and Canary Probes
type: project
status: not-started
blocked: false
summary: The untrusted-tier egress proxy and the coding-agent zone's resolver in VLAN 45, the flows that reach them from the coding-agent and DMZ zones, the address filter that keys them, and canary probes that check the coding-agent boundary from outside the host.
decision: ADR-0116/0
also_implements: [ADR-0053/0]
super_project: coding-agent-host
allowed_paths:
  - docs/topics/infra/coding-agent-network.md
  - docs/topics/infra/egress-proxy.md
  - docs/topics/infra/network-boundary-checks.md
  - docs/topics/infra/scratch-gateway-runs.md
  - docs/topics/infra/tofu/opnsense-gateway.md
  - tofu/*.tf
  - tofu/tests/**
  - tofu/scratch/opnsense/runs/**
  - ansible/roles/egress_proxy/**
  - ansible/roles/opnsense_gateway/**
  - ansible/playbooks/egress-proxy.yaml
  - ansible/inventory/inventory.yaml
  - ansible/inventory/group_vars/egress_*.yaml
  - ansible/tests/test_egress_*.py
  - ansible/tests/test_opnsense_*.py
  - tools/network_checks/**
  - tools/tests/network_checks/**
sweep_terms:
  - VLAN 45
  - 192.168.45
depends_on:
  - project: PROJ-coding-agent-network
    reason: the canary probes run from a VM in the coding-agent zone, and the untrusted tier's resolver serves it
  - project: PROJ-egress-trusted-tier
    reason: the untrusted tier is the second instance of the `egress_proxy` role, in the VLAN 45 zone and with the address filter that project builds
---

# Untrusted-Tier Egress and Canary Probes

Builds the only way out of the zones that hold untrusted content, the coding-agent zone and the DMZ, and the independent check that the coding-agent boundary holds. The coding-agent zone itself (VLAN, default-deny rules, laptop-only route) is [`coding-agent-network.md`](coding-agent-network.md). The egress zone, the `egress_proxy` role, the address filter and the trusted tier for the management zone are [`egress-trusted-tier.md`](egress-trusted-tier.md), which this project builds on. [`gatehouse.md`](gatehouse.md) needs the untrusted tier for the DMZ.

## Scope

The untrusted-tier proxy VM with its allowlist, the coding-agent zone's resolver on that VM, the flows into VLAN 45 from the coding-agent zone and the DMZ, the address filter set on the VMs that tier serves, and canary probes run from a VM in the coding-agent zone, outside the host. Not in scope: the coding-agent zone's VLAN, rules and route ([`coding-agent-network.md`](coding-agent-network.md)), VLAN 45, the role, the trusted tier and the temporary rule for a down trusted tier ([`egress-trusted-tier.md`](egress-trusted-tier.md)), the hosts that use a proxy ([`coding-agent-host.md`](coding-agent-host.md), [`operator-host-takeover.md`](operator-host-takeover.md), [`gatehouse.md`](gatehouse.md)), and the gateway's play and rebuild themselves ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md)). The flows in the play are in scope, as Stage 1; the proxy's configuration is the `egress_proxy` role's, not the play's.

## Decision

Implements [ADR 0116 (Egress for default-deny zones)](../decisions/0116-internet-egress-for-hosts-in-default-deny-zones/revision-000.md), `approved`, which gates this project. It also carries out [ADR 0053 (Coding-agent network reach)](../decisions/0053-network-reach-of-the-coding-agent-host/revision-000.md), `approved`, named in `also_implements:`: the coding-agent zone's outbound path and resolver are the untrusted tier and its VM. [`coding-agent-network.md`](coding-agent-network.md) builds that revision's zone and this project closes after it, so this project accepts that revision when it closes. Closing needs both revisions `accepted`, or named by a project that remains. [`egress-trusted-tier.md`](egress-trusted-tier.md) and [`operator-host-takeover.md`](operator-host-takeover.md) also name ADR 0116, so it stays `approved` while either remains; whichever of this project and [`operator-host-takeover.md`](operator-host-takeover.md) closes last sets it `accepted`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The untrusted tier's flows in the gateway's play: the proxy port and the resolver port in VLAN 45 from the coding-agent zone and the DMZ, each from its consumers' addresses, and the matching flows in the flow list. The flows are written in the play and rehearsed on a scratch gateway, and are not built by hand on the live gateway | Not started | `--check --diff` reports no change on a scratch gateway and the flows pass |
| 2 | The untrusted-tier proxy VM, built by Tofu and Ansible in VLAN 45 with the `egress_proxy` role, once the production gateway is rebuilt from the play and the play has applied the zone and Stage 1's flows. It carries the coding-agent zone's allowlist derived from what Claude Code and the repo's tooling fetch plus the Tailscale domain for the DMZ, rendered from the one source, and the resolver with no internal zone | Not started | A canary VM at a consumer's address reaches every destination its tier allows and no other, the trusted tier's consumers are refused by this tier, an internal name does not resolve through the zone's resolver while a public one does, and the test that renders every allowlist from its source fails on an untrusted consumer without one |
| 3 | Canary probes from outside the future host | Not started | Probes to the secrets store, CD agent, operator host, managed hosts, workstation, and Proxmox management address all fail, and the allowlisted destinations work |
| 4 | The per-VM IP filter, which [`egress-trusted-tier.md`](egress-trusted-tier.md) adds to the VM module, set in the Tofu of the VMs this tier serves, each with its own address | Not started | A scratch VM in the coding-agent zone and one in the DMZ that send as another consumer's IPv4 address are dropped, and the proxy keys on the address it sees |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] Outbound traffic from the coding-agent zone and the DMZ passes only through the untrusted tier's proxy, and each consumer is admitted only to its own allowlist.
- [ ] Canary probes from a VM in the coding-agent zone, run outside the coding-agent host, confirm every prohibited flow fails and every allowlisted destination works.
- [ ] The untrusted tier's allowlists are generated from the one source in the repo and applied by code, and the canary probes still pass after the production gateway is rebuilt.
- [ ] The untrusted tier is described in the topic docs `docs/topics/infra/egress-proxy.md` and `docs/topics/infra/coding-agent-network.md`, and those docs match an export of the rule set.

## Risks

- The allowlists need upkeep as tooling changes.
- Docker Hub and other registries sit behind shared CDN addresses; a proxy that filters on host name only may still be broad.
- The proxy cannot be built until the zone's rules are applied to the production gateway through its play ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md)). The zone is never built by hand on the live gateway.

## Open items

- The coding-agent host's and the DMZ console's VMs are built by [`coding-agent-host.md`](coding-agent-host.md) and [`gatehouse.md`](gatehouse.md). Until they are declared, Stage 4 shows the filter on scratch VMs in their zones, and each project sets the module's input when it builds its VM.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
