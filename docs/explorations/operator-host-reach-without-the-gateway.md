---
id: EXP-operator-host-reach-without-the-gateway
title: "How does the operator host reach the node while the gateway is down?"
type: exploration
status: open
summary: "Whether the gateway rebuild's detour through the physical bridge should stay, or the operator host should keep a standing path to the node that does not cross the gateway."
topic: deployment-platform
related: [ADR-0058, ADR-0103]
---

# How does the operator host reach the node while the gateway is down?

Rebuilding or repairing the gateway stops it, and the operator host runs behind it. Whatever
the work needs from the node has to come over a path that does not cross the gateway for as
long as it is down, or the work waits for the gateway to return. The rebuild moves the operator
host's NIC to the physical bridge for the window, with the move scripted
([`move_vm_nic.sh`](../topics/disaster-recovery/rebuild-tools.md#move_vm_nicsh)). Whether that
stays the way, or the host keeps a standing path, is not decided.

## What bears on it

- **What the host needs.** The node-side steps (`qm`, `retire_vm.sh`, the first-boot script)
  need only SSH to the node. The Tofu create needs the Proxmox API and Tofu's state, which is
  held in an R2 bucket ([ADR 0103](../decisions/0103-tofu-state-backend.md)), so it also needs
  the Internet. The provider plugins are cached after an `init`.
- **The node's name.** The Proxmox endpoint is addressed by name, and a connection by the
  node's IP address fails certificate verification, so the host needs the name to resolve
  without the gateway's DNS.
- **Where the rules live.** Today the gateway's rules decide which hosts reach the node, so a
  path that does not cross it is not subject to them
  ([`opnsense-vm.md`](../topics/infra/tofu/opnsense-vm.md#rebuilding-the-production-gateway)).
- **Not examined.** Whether the node's firewall is on and what it would hold for a second
  address, whether the node's web proxy answers on an address of a new bridge, and where the
  operator host's own project plans its reach to the node
  ([`operator-host.md`](../topics/infra/operator-host.md)).

## Options

- **Keep the detour.** The NIC moves to the physical bridge for the window, with a hosts
  entry for the node's name and a fixed address for its return. No new standing path and
  nothing to maintain. The address and the hosts entry stay manual, a person runs the NIC move
  from another machine, and the host has the Internet and the physical network for the window.
- **A bridge with no uplink for the operator host.** A second NIC on a bridge with no physical
  port, and an address for the node on it. The host reaches the node's SSH and API without the
  Internet. The Tofu steps then have no route to the state bucket and need another answer, such
  as a local state for the window, and the node's firewall must admit only the operator host's
  address on it.
- **The same bridge with the node forwarding out.** The node NATs the operator host to the
  Internet. It restores the Tofu steps and makes the node a second gateway for one host, which
  contradicts the reason for an isolated bridge.
- **Work from a device on the physical network.** It needs the credentials and the state
  backend there, which widens where they are held ([ADR 0058](../decisions/0058-operator-work-host.md)
  decides where operator work runs).

## Leaning

The detour, as written and scripted, while rebuilds are rare. An isolated bridge becomes worth its
cost if the gateway has to be stopped often, and it first needs an answer for the state bucket.
Finding that the node's address on a new bridge cannot be firewalled to one host would remove it.
