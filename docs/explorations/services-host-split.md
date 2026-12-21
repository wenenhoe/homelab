---
id: EXP-services-host-split
title: "Which of the `services` host's apps should share a host and a network?"
type: exploration
status: open
summary: "Whether the apps on `services` that fetch from a named address or process a supplied file should run elsewhere, or be contained on the host, and what each would cost."
topic: security-hardening
related: [ADR-0114, ADR-0116]
---

# Which of the `services` host's apps should share a host and a network?

`services` runs the primary DNS server and a set of utility apps on one Docker host. Some of
those apps fetch from an address a client names, or process a file a client supplies. The
question is whether any of them should run elsewhere or under a limit the others do not
have, and what would be gained and given up.

## What bears on it

- **What runs there.** `caddy`, `beszel-agent`, `bind9`, `bentopdf`, `cobalt`, `dashy`, `kms`,
  `librespeed`, `shlink` and `wastebin` ([coverage](https://wenenhoe.github.io/homelab/dr-coverage/)).
  `bind9` is the primary of every zone, with a secondary on `storage`; `kms` publishes port 1688
  to activation clients; `dashy` makes status requests to the services it links
  ([`dashy.md`](../topics/records/dashy.md#observability)), so it needs internal addresses.
- **Who shares the network.** `services`, `play`, `security`, `storage` and the Tailscale
  router are all in VLAN 20, and the gateway's rules do not apply between them
  ([`vm-provisioning.md`](../topics/infra/vm-provisioning.md#vmid--vlan--ip-scheme)).
- **What is not known.** Whether `cobalt` can reach other internal addresses
  ([`cobalt.md`](../topics/records/cobalt.md#threat-model)) and whether `bentopdf` makes outbound
  calls ([`bentopdf.md`](../topics/records/bentopdf.md#threat-model)); both stay `Unknown` in
  their records.
- **What the DMZ is.** [ADR 0114](../decisions/0114-remote-series-landing.md) defines the DMZ for
  hosts that parse untrusted content and are reached over the tailnet: its interface denies every
  private range outbound and nothing inside the lab initiates to it. Its Internet traffic goes
  through the allowlist proxy of [ADR 0116](../decisions/0116-egress-for-default-deny-zones.md),
  and a host-name allowlist cannot list the sites an app like `cobalt` fetches, so the DMZ as
  defined does not suit an app that needs the open Internet.
- **What a new host costs.** A Tofu module and inventory entry, a catalog route set under its
  own `caddy_domain` (so the apps' host names change), a DNS zone, a per-host backup credential
  scoped to its own objects, a service record for anything new, and patching. The node's headroom
  is recorded in decision prose ([ADR 0035](../decisions/0035-container-orchestration.md)), not as
  a budget kept current.

## Options

- **Leave the host as it is and settle the unknowns.** Test `cobalt`'s redirect handling and
  watch `bentopdf`'s outbound traffic. It costs a check and changes nothing else.
- **Deny the lab's private ranges to the fetching containers on the host itself.** A rule in the
  host's firewall chain for the containers' network, applied by the host's Ansible role, that
  allows the Internet and the addresses the app needs and refuses every lab range, whatever the
  application was led to fetch. It works inside VLAN 20 where the gateway cannot, adds no host
  and no name, and does not rely on the application's own check. It costs a rule set to keep right
  when a subnet is added, and it does not stop a container that escapes onto the host.
- **Split by role inside VLAN 20.** One host for the infrastructure and one for the utility apps.
  It separates the Docker hosts and not the network, and renames every utility app's URL.
- **Move only the apps that fetch or parse untrusted content to a DMZ host.** A network boundary
  between them and the rest of VLAN 20, at a host's cost, tailnet-only reach for their users, and a
  DMZ egress mode ADR 0114 does not define.
- **One VM per app.** The strongest separation at about a host for each of seven apps, and lost on
  cost before it is weighed.
- **Drop or replace an app that is not used enough to justify containment.**

## Leaning

The host-side rule, since it is the smallest change that bounds where a fetching container can
connect and does not depend on the application: the fetching containers may reach the Internet and
no lab range. A DMZ move adds a boundary the rule does not, at a host's cost; it is for the case
where the host itself must be protected from the container. What would change it: the unknowns
turn out to settle against an app, or the rule's upkeep proves heavier than a host.
