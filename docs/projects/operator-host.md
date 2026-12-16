---
id: PROJ-operator-host
title: Operator Host
type: project
status: building
blocked: false
summary: A headless VM in VLAN 25, reachable only from the maintainer's laptop, with its network rules, tailnet route and hardened baseline, ready to take the controller.
decision: ADR-0058/0
allowed_paths:
  - ansible/roles/operator_host/**
  - ansible/playbooks/operator-host.yaml
  - ansible/inventory/inventory.yaml
  - ansible/inventory/group_vars/operator_host.yaml
  - ansible/inventory/group_vars/all/main.yaml
  - ansible/inventory/host_vars/tailscale.yaml
  - ansible/molecule-coverage/thresholds.yaml
  - ansible/tests/playbook_tiers.toml
  - docs/topics/infra/operator-host.md
  - docs/topics/infra/tailnet-policy.md
  - docs/topics/infra/network-infra.md
  - docs/topics/infra/vm-provisioning.md
  - docs/topics/infra/host-hardening.md
  - docs/topics/infra/qemu-guest-agent.md
  - docs/topics/infra/tofu/opnsense-gateway.md
  - docs/topics/deploy/ansible.md
  - docs/topics/testing/molecule-testing.md
  - tofu/operator_host.tf
  - tofu/variables.tf
  - tofu/tests/root.tftest.hcl
  - docs/topics/infra/tofu/ubuntu-vms.md
  - docs/topics/infra/tofu/state-and-credentials.md
also_implements:
  - ADR-0043/0
super_project: controller-separation
---

# Operator Host

Builds the small host that will run the controller away from the workstation: the VLAN and its rules, the tailnet route and policy, the hardware-backed key, and the VM with its role. Staged because the network zone and the host are separate changes. Moving the controller's tooling and credentials onto it is [`operator-host-takeover.md`](operator-host-takeover.md), which starts once this host exists.

## Scope

VLAN 25 and its rules, the Tailscale route and ACL for it, the VM, and an `operator_host` role. Not in scope: the egress allowlist and moving the toolchain and credentials onto the host ([`operator-host-takeover.md`](operator-host-takeover.md)), setting up the laptop as the workstation ([`workstation-management.md`](workstation-management.md)), retiring VM 401 ([`vm-401-retirement.md`](vm-401-retirement.md)), and shrinking the credentials as the CD agent lands ([`cd-agent.md`](cd-agent.md), [`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md)).

Not in: `tools/`, `restore_all.py` and the playbooks, which the flows below were read from and this project does not edit.

## Decision

Implements [ADR 0058 (Operator work host)](../decisions/0058-where-operator-work-runs/revision-000.md), `approved`, with no open assumption. [`operator-host-takeover.md`](operator-host-takeover.md) names the same revision, and the last project to close sets it `accepted`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | VLAN 25 with default-deny rules built by hand, its tailnet grant, and the hardware-backed key | Done | The laptop logs in to a scratch VM in the VLAN with a key on each token; the coding-agent VLAN and every other tailnet node cannot reach it |
| 2 | VM 252 and the `operator_host` role, applied locally, including the hardening baseline's role | In progress | The role converges idempotently, SSH accepts only the dedicated hardware-backed keys, both tokens log in to the operator host, and a login with no token present fails |

Stage status is `Not started`, `In progress`, or `Done`.

### Stage 2 — what is left

The role, its playbook, its inventory entry and its Molecule scenarios are written and described in [`operator-host.md`](../topics/infra/operator-host.md). What remains is the maintainer's, on the real machine, in this order: build the VM ([Building the VM](../topics/infra/operator-host.md#building-the-vm)), apply the role to it twice ([Applying the role](../topics/infra/operator-host.md#applying-the-role)), then run the [checks](../topics/infra/operator-host.md#verifying): both tokens log in and no token fails. The stage is done when the checks pass, and the change that marks it done also updates the reserved row of [`vm-provisioning.md`](../topics/infra/vm-provisioning.md#vmid--vlan--ip-scheme).

### Stage 1 — required flows

Read from the playbooks, `tools/`, `restore_all.py`, and the docs. All are outbound from VLAN 25; the only inbound flow is SSH from the laptop's route.

| Destination | Port | Used for |
| :--- | :-: | :--- |
| Managed hosts, `tailscale` (VM 202), and later the coding-agent host and CD agent | 22 | Ansible, restore, provisioning |
| `security` | 8200 | OpenBao API (Ansible, `hvac`, `bao`) |
| `security` | 22 | Reading step-ca's root cert; `init.py` and `unseal.py` over paramiko |
| `storage` | 443, 8333 | S3 through Caddy for `restore_all.py`'s rclone |
| Proxmox node | 8006 | Tofu |
| OPNsense | HTTPS | The gateway's Ansible play, later |
| Internal DNS | 53 | The `internal.` and `lan.` zones |

Internet, over 443: GitHub (`git pull`, the `bao` binary, provider releases), PyPI, Ansible Galaxy, the OpenTofu registry, Ubuntu mirrors, Telegram, Cloudflare (API and R2), Backblaze B2, and Oracle Cloud (identity, object storage, and the Identity Domain URL).

## Acceptance criteria

- [ ] SSH to the operator host fails from a VM in the coding-agent VLAN, from any tailnet node other than the laptop, and from the laptop with no token present.
- [ ] The operator host runs no desktop, browser, or software that handles untrusted content, and holds no push credential.
- [ ] The host's network rules, route and role are described in `docs/topics/infra/operator-host.md`.
- [ ] The host's effective apt configuration passes the checks in [`host-hardening.md`](../topics/infra/host-hardening.md#verifying-a-host); the last project to close that names [ADR 0043 (Host hardening baseline)](../decisions/0043-host-os-hardening-baseline/revision-000.md) sets it `accepted`.

## Agent handoff

- **Allowed to change:** `allowed_paths` in the frontmatter.
- **Must not change:** other hosts' inventory entries, the `all.vars` SSH key, existing OpenBao policies.
- **Relevant files and interfaces:** `ansible/inventory/inventory.yaml`, `docs/topics/infra/network-infra.md`.
- **Required checks:** `pre-commit run --all-files`; the role's Molecule scenario.

## Risks

- OPNsense rules for VLAN 25 are carried by the gateway's play, in the [zone policy](../topics/infra/tofu/opnsense-gateway.md#zone-policy).
- The laptop is the workstation and holds the only key to this host. The key is hardware-backed, and losing both tokens means recovery through the Proxmox node.
- The node has limited headroom for another VM.
- A tailnet policy edit is tailnet-wide and can lock out access.

## Open items

- Tofu's flows come from the docs, not code, since no Tofu exists yet. The Proxmox provider may need SSH to the node for some resources; check when the Tofu skeleton lands.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
