---
id: EXP-operator-address-binding
title: "How should a source address that a firewall rule trusts be tied to one machine?"
type: exploration
status: open
summary: "Whether the operator host's address should be bound to that machine at the gateway, at the hypervisor's network interface, or replaced by an identity the rules can check."
topic: security-hardening
related: [ADR-0089, ADR-0058]
---

# How should a source address that a firewall rule trusts be tied to one machine?

The gateway's management and operator rules admit a source by its address: the operator
host's, and until it is retired VM 401's
([ADR 0089](../decisions/0089-opnsense-configuration.md)). A rule that trusts an address
presumes the address names one machine. The question is which layer should make that
true, and whether an address is the right thing to trust at all.

## What bears on it

- **What is trusted.** Only the operator host and VM 401 can be told apart by source
  address, because the maintainer's remote access arrives through a subnet router that
  rewrites the source ([ADR 0089](../decisions/0089-opnsense-configuration.md#context)). The
  rules are written against that list of addresses.
- **Where an address can be bound.** The DHCP reservation gives a machine its address and
  keeps it outside the pool. A binding to the machine's MAC could be enforced by the
  gateway, if it can pin it, or by the hypervisor on each guest's interface, if its
  per-interface filter can be used for a bridge of this shape.
- **What the rules could check instead.** A host identity that does not depend on the
  address: a credential presented on the connection, or a path that only the operator
  host has. Each moves the question from the network layer to the service's own login.
- **Not examined.** Whether the hypervisor's per-interface address filter is available
  for the guests on these bridges and what turning it on does to the other guests, and
  whether the gateway can pin an address to a MAC for a statically reserved host.

## Options

- **Bind at the hypervisor.** An address and MAC filter on the operator host's and
  VM 401's interfaces. It acts before the traffic reaches the gateway and costs a setting
  per guest and a change to the Tofu that declares the guests, and each rebuilt or
  renamed guest must carry it.
- **Bind at the gateway.** A static neighbour entry or a MAC match in the rule, so the
  address is accepted only from the reserved machine. It keeps the control with the rules
  that rely on it and costs a place in the configuration for the MAC, which then has to
  follow the machine when its interface is replaced.
- **Check something other than the address.** Move the trust to an identity the service can
  verify, so the rule no longer decides who is the operator host. It removes the
  presumption instead of enforcing it and costs a new credential path to each service the
  rules guard.
- **Keep the address as the identity.** The cheapest, with the presumption written down
  beside the rules that make it.

## Leaning

Bind at the hypervisor, since the guests' interfaces are declared in one place and the
filter acts before the gateway sees the traffic. What would change it: the filter turns out
to apply to every guest on the bridge or to need the node's firewall turned on, in which
case the gateway is the cheaper layer.
