# System Overview

The current fleet, at a glance: the app hosts (`managed_hosts`), the
infrastructure hosts outside that group (`tailscale`, `cd-agent`), and the
operator's own machine as `controller`. This is deliberately a 10,000-ft
view — for the actual components on each host and how they talk to
each other, see the low-level diagrams below.

```mermaid
flowchart TB
    clients(["Anything reaching<br/>a public hostname"])
    controller(["controller<br/>(operator's machine —<br/>never gets Docker or an app)"])

    subgraph hosts["App hosts (managed_hosts)"]
        services["services<br/>DNS (BIND9), utility apps"]
        play["play<br/>Minecraft"]
        security["security<br/>LLDAP, Tinyauth, step-ca,<br/>OpenBao, Beszel hub"]
        storage["storage<br/>SeaweedFS, cloud_sync"]
        services & play & security -- "nightly,<br/>GPG-encrypted" --> storage
    end
    tailscale["tailscale<br/>subnet router<br/>(network_infra,<br/>patching only)"]
    cdagent["cd-agent<br/>pull-based CD jobs<br/>(cd_agent)"]

    cloud[("Offsite cloud targets<br/>(R2 / B2 / OCI)")]

    clients --> hosts
    storage -- "already-encrypted,<br/>relay onward" --> cloud
    controller -. "ansible-playbook<br/>(no manual host step)" .-> hosts
    controller -. "AppRole login,<br/>fetch secrets" .-> security
    controller -. "maintenance.yaml" .-> tailscale
    controller -. "cd-agent.yaml" .-> cdagent
    %% Invisible links set the hosts outside the group below it, so the drawing stays narrow.
    storage ~~~ tailscale
    cloud ~~~ cdagent
```

## Low-level diagrams

| Diagram | Covers |
| :--- | :--- |
| [`reverse-proxy-and-dns.md`](reverse-proxy-and-dns.md) | How a hostname resolves and reaches the right host's Caddy, per-host wildcard TLS via DNS-01. |
| [`auth-flow.md`](auth-flow.md) | Tinyauth forward-auth + LLDAP, and the one host that skips it. |
| [`secrets-and-credentials-flow.md`](secrets-and-credentials-flow.md) | `controller`'s day-to-day OpenBao secrets fetch, and cloud credential rotation plus the R2 per-read watcher. |
| [`backup-and-restore-data-flow.md`](backup-and-restore-data-flow.md) | Backup path in full (app host to SeaweedFS to cloud) and restore reversing it. |

`deployment-flow.md`'s own play-order diagram covers how `controller`
actually converges every host — not repeated here since it's one
diagram illustrating that one doc.

## What this deliberately leaves out

- Per-app compose services within a host — that's
  [`adding-an-app.md`](../topics/deploy/adding-an-app.md) and each app's own doc, listed in
  [`topics/README.md`](../topics/README.md).
- The credential-scoping detail behind each arrow into SeaweedFS/cloud —
  see [`backup-threat-model.md`](../topics/disaster-recovery/backup-threat-model.md) and
  [`cloud-credentials/scoping.md`](../topics/security/cloud-credentials/scoping.md).
- The VMs OpenTofu provisions on Proxmox —
  [`vm-provisioning.md`](../topics/infra/vm-provisioning.md) says what is
  built and what is not.
