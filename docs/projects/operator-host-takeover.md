---
id: PROJ-operator-host-takeover
title: Operator Host Takeover
type: project
status: not-started
blocked: false
summary: The trusted-tier egress allowlist for VLAN 25, then the controller's toolchain and credentials moved onto the operator host.
decision: ADR-0058
also_implements: [ADR-0116]
plan: draft
super_project: controller-separation
depends_on:
  - project: PROJ-egress-trusted-tier
    reason: the VLAN 25 allowlist goes through the trusted-tier proxy that project builds
---

# Operator Host Takeover

Moves the controller off the workstation onto the host [`operator-host.md`](../topics/infra/operator-host.md) describes, so the workstation can be stripped ([`vm-401-retirement.md`](vm-401-retirement.md)). Staged because the host's outbound traffic is restricted to an allowlist before it holds any credential, and each credential then moves as a step to prove.

## Scope

The VLAN 25 allowlist on the trusted-tier egress proxy, and moving the toolchain and credentials onto the host: `main-domain`, a freshly issued AppRole secret, the Tofu credentials file and the state backend's two env files ([ADR 0048 (Tofu credentials)](../decisions/0048-tofu-credentials.md), [`state-and-credentials.md`](../topics/infra/tofu/state-and-credentials.md)) and the shared SSH key. Not in scope: building the host ([`operator-host.md`](../topics/infra/operator-host.md)), the proxy, its zone and its role ([`egress-trusted-tier.md`](egress-trusted-tier.md)), stripping and retiring VM 401 ([`vm-401-retirement.md`](vm-401-retirement.md)), and shrinking the credentials as the CD agent lands ([`cd-agent.md`](cd-agent.md), [`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md)).

## Decision

Implements [ADR 0058 (Operator work host)](../decisions/0058-operator-work-host.md), `approved`, with no open assumption. The proxy it relied on is [ADR 0116 (Egress for default-deny zones)](../decisions/0116-egress-for-default-deny-zones.md). This project also carries out that record, `approved` and named in `also_implements:`: the trusted tier [`egress-trusted-tier.md`](egress-trusted-tier.md) builds has no consumer until this project's allowlist exists, so the record stays `approved` while this project remains. [`coding-agent-egress.md`](coding-agent-egress.md) also names it, so whichever of the two closes last sets it `accepted`. The project that closes last sets ADR 0058 `accepted`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The VLAN 25 allowlist on the trusted-tier proxy | Not started | A canary in VLAN 25 reaches every allowlisted destination and no other |
| 2 | Move the controller: toolchain and shell profile ([`operator-host.md`](../topics/infra/operator-host.md#the-shell-on-the-host)), `main-domain`, a freshly issued AppRole secret, the Tofu credentials file, the shared SSH key. No credential moves before Stage 1 | Not started | A deploy in check mode, a `tofu plan`, and an `openbao_utils.shell` login all succeed from the operator host, and then `vault-bootstrap` is bound to the host's address and the lldap web route is limited to it |

Stage status is `Not started`, `In progress`, or `Done`.

### Required flows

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

- [ ] Every operation the controller performs today succeeds from the operator host.
- [ ] Outbound from VLAN 25 reaches only the allowlisted destinations.
- [ ] `vault-bootstrap` accepts a login only from this host's address, set after the first login from it succeeds ([`vault-bootstrap.md`](../topics/security/openbao/vault-bootstrap.md)), and a login from the workstation is refused.
- [ ] The lldap web route accepts requests only from this host's address, through a Caddy `remote_ip` matcher on that route. The address is one variable, shared with the `vault-bootstrap` bind, so the migration changes it once. A request from the workstation is refused.
- [ ] The resulting behavior, including the restore procedure, is described in `docs/topics/infra/operator-host.md`.

## Agent handoff

- **Allowed to change:** not scoped yet; `allowed_paths` is added, in its own change, before an agent implements a stage.
- **Must not change:** other hosts' inventory entries, the `all.vars` SSH key, existing OpenBao policies.
- **Relevant files and interfaces:** `ansible/inventory/inventory.yaml` (the `controller` group), `docs/topics/security/openbao/auth.md` (issuing a new AppRole secret), `docs/topics/infra/network-infra.md`.
- **Required checks:** `pre-commit run --all-files`.

## Risks

- This project is on the critical path for stripping the workstation.
- The Tofu credentials file is the only copy of those credentials on the host; moving it means issuing replacements rather than copying the old ones off the workstation.

## Open items

- Tofu's flows are read from the docs, not from a run. The Proxmox provider may need SSH to the node for some resources beyond port 8006: check when `tofu plan` first runs from the host.
- The restore procedure on this host: import the backup GPG private key for the restore only, then remove it. It belongs in `docs/topics/infra/operator-host.md`.
- The lldap route's allow-list is built once this host answers: until then the address it would name belongs to the workstation, and limiting the route to a host that is not yet in use would lock the directory's web interface out.
- Binding the interim controller AppRole to this host's CIDR until the retirement project deletes it. Cheap, but only worth doing if the retirement is far off.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
