---
id: PROJ-egress-trusted-tier
title: Trusted-Tier Egress Proxy
type: project
status: building
blocked: false
summary: The egress zone in VLAN 45, the trusted-tier proxy that gives the management zone its only way to the Internet, the per-VM address filter that keys it, and the temporary rule for a down proxy.
decision: ADR-0116
super_project: controller-separation
allowed_paths:
  - docs/topics/infra/egress-proxy.md
  - docs/topics/deploy/ansible.md
  - docs/topics/testing/molecule-testing.md
  - docs/topics/infra/vm-provisioning.md
  - docs/topics/infra/network-boundary-checks.md
  - docs/topics/infra/scratch-gateway-runs.md
  - docs/topics/infra/tofu/opnsense-gateway.md
  - docs/topics/infra/tofu/opnsense-scratch-gateway.md
  - docs/topics/infra/tofu/ubuntu-vms.md
  - tofu/*.tf
  - tofu/modules/proxmox_ubuntu_vm/**
  - tofu/tests/**
  - tofu/scratch/ubuntu/**
  - tofu/scratch/opnsense/runs/**
  - ansible/roles/egress_proxy/**
  - ansible/filter_plugins/egress_proxy.py
  - ansible/roles/opnsense_gateway/**
  - ansible/playbooks/egress-proxy.yaml
  - ansible/inventory/inventory.yaml
  - ansible/inventory/group_vars/egress_*.yaml
  - ansible/molecule-coverage/thresholds.yaml
  - ansible/tests/test_egress_*.py
  - ansible/tests/test_opnsense_*.py
  - ansible/tests/playbook_tiers.toml
  - tools/network_checks/**
  - tools/tests/network_checks/**
sweep_terms:
  - VLAN 45
  - 192.168.45
---

# Trusted-Tier Egress Proxy

Builds the way out of the management zone, which denies direct Internet access: the egress zone the proxies sit in, the trusted tier's proxy and the `egress_proxy` role that configures it, the address filter that makes its allowlist keys hold, and the rule that admits the operator host directly while the proxy is down. [`operator-host-takeover.md`](operator-host-takeover.md) needs this tier for VLAN 25 and nothing else from the coding-agent zone, so it is a project of its own and not a stage of [`coding-agent-egress.md`](coding-agent-egress.md), which builds the untrusted tier on what this project leaves.

## Scope

VLAN 45 and its interface rules for the trusted tier's consumers, the trusted-tier proxy VM, the `egress_proxy` role (both tiers' shape, configured here for the trusted tier) and the one source its allowlists are rendered from, the tunnel probe of the boundary checks, the per-VM IP filter as an input of the VM module and set on the trusted tier's consumer VMs, and the temporary rule that admits the operator host directly when the proxy is down.

Not in scope: the untrusted tier, its VM, the coding-agent zone's resolver, and the flows into VLAN 45 from VLANs 30 and 35 ([`coding-agent-egress.md`](coding-agent-egress.md)); each consumer's own allowlist entries, which its project adds to the source ([`operator-host-takeover.md`](operator-host-takeover.md) adds the operator host's); the CD agent's VM, which carries the filter as [`cd-agent.md`](cd-agent.md) builds it; narrowing the `management-wan` flow, which [`operator-host-takeover.md`](operator-host-takeover.md) does once an allowlist exists; and the gateway's play and rebuild themselves ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md)). The zone's configuration in the play is in scope, as Stage 1; the proxy's configuration is the `egress_proxy` role's, not the play's.

## Decision

Implements [ADR 0116 (Egress for default-deny zones)](../decisions/0116-egress-for-default-deny-zones.md), `approved`, which gates this project. The record also names [`coding-agent-egress.md`](coding-agent-egress.md) in `decision:` and [`operator-host-takeover.md`](operator-host-takeover.md) in `also_implements:`. This project closes before both, since each depends on it, so it closes without touching the revision; whichever of the other two closes last sets it `accepted`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Carry the zone in the gateway's play: VLAN 45 in the role's zones as `opt7`, which the seed already gives it, its interface rules for the trusted tier's consumers (the proxy port from the operator host and the CD agent, SSH from the host that provisions it, the Internet outbound and every private range denied but the gateway's own address), and the flows to it in the flow list. The play holds no allowlist: the proxy role renders them. The zone is written in the play and rehearsed on a scratch gateway, and is not built by hand on the live gateway | Done | `--check --diff` reports no change on a scratch gateway and the egress zone's flows pass |
| 2 | The trusted-tier proxy VM, built by Tofu and Ansible in VLAN 45 once the production gateway is rebuilt from the play and the play has applied Stage 1's zone. The `egress_proxy` role renders each consumer's allowlist from the one source in the repo and is written to configure either tier. The tunnel probe joins the boundary checks. The source starts with the entries its canary stands for; each consumer's project adds its own | Done | A canary VM at a consumer's address reaches every destination its allowlist lists and no other, an address that is no consumer's is refused, and a test that renders every allowlist from its source fails on a consumer without one and on a name rendered for a tier it is not listed for |
| 3 | The per-VM IP filter as an input of the VM module, set on the operator host's VM with its own address, with the node's datacenter firewall on | Not started | A scratch VM that sends as another consumer's IPv4 address is dropped, and the proxy keys on the address it sees |
| 4 | The temporary rule for a down proxy, switched by a variable in the play | Not started | Applying it admits the operator host to the state backend's and the providers' endpoints, removing it restores the deny, and a rule left in place is reported by `--check` as a changed task named for the rule |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] Outbound traffic from the management zone passes only through the trusted tier's proxy, and each consumer is admitted only to its own allowlist.
- [ ] The allowlists are generated from one source in the repo and applied by code, and the canary passes after the production gateway is rebuilt.
- [ ] The proxy, the zone and the temporary rule are described in the topic doc `docs/topics/infra/egress-proxy.md`, and its zone rules match an export of the rule set.
- [ ] A project that adds a zone or a flow between zones carries the `flows.yaml` entries in the same change.

## Agent handoff

- **Allowed to change:** `allowed_paths` above.
- **Must not change:** the untrusted tier's flows and allowlist, the coding-agent zone's rules, other hosts' inventory entries.
- **Relevant files and interfaces:** `ansible/roles/opnsense_gateway/**` (the zones list and the zone policy), `tofu/modules/proxmox_ubuntu_vm/**`, `tools/network_checks/flows.yaml`.
- **Required checks:** `pre-commit run --all-files`; the `egress_proxy` role's Molecule scenario.

## Risks

- The proxy cannot be built until the zone's rules are applied to the production gateway through its play ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md)). The zone is never built by hand on the live gateway.
- A trusted-tier outage blocks Tofu until the VM is rebuilt or the temporary rule is applied.
- A change to the trusted tier's allowlist is a security-relevant change to review.
- Docker Hub and other registries sit behind shared CDN addresses; a proxy that filters on host name only may still be broad.

## Open items

- Whether the operator host and the CD agent run hooks or builds that pull from a container registry. If they do, the trusted tier's allowlist needs that registry, and a registry behind a shared CDN is the broad case in the risks.
- The CD agent's VM is not declared in Tofu yet; its project sets the filter input when it builds the VM.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
