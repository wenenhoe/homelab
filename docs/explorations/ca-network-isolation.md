---
id: EXP-ca-network-isolation
title: "Should the internal CA be reachable only by the containers that need it?"
type: exploration
status: open
summary: "Whether step-ca should leave the shared proxy network and sit on one of its own, and what that costs the certificate consumers."
topic: security-hardening
related: [ADR-0007, ADR-0009]
---

# Should the internal CA be reachable only by the containers that need it?

The CA's API listens on port 9000 of the `caddy-proxy` network, which the proxied apps on
its host also join. Issuance rests on the provisioner password and renewal on holding a
current certificate. The question is whether the CA should share that network at all, or sit
on one that only its consumers' issuing containers join.

## What bears on it

- **Who calls it.** Issuance and renewal run in `smallstep/step-cli` containers that
  `step_ca_cert` and its systemd units start, on the network named by
  `step_ca_cert_network_name`, which defaults to `caddy-proxy`
  ([`step-ca.md`](../topics/records/step-ca.md#dependencies)). The apps themselves do not call the CA.
- **Why it is on the shared network.** It has no Caddy route and publishes no port, so that
  network is its only way to be reached ([`step-ca.md`](../topics/records/step-ca.md#exposure)).
- **The health check** runs from inside the container and does not need the network.
- **Where the network is assumed.** Each Molecule scenario that starts the CA, and the units
  and fixtures that start the step-cli containers.
- **Not examined.** Which other containers reach port 9000 today, and what each scenario
  that starts the CA assumes about the network. The record leaves the first open
  ([`step-ca.md`](../topics/records/step-ca.md#threat-model)).

## Options

- **A network of its own.** The CA and the step-cli containers join it, and the apps stay on
  `caddy-proxy`. It costs a new network on each host that runs a consumer, a change to the
  default in `step_ca_cert` and its units, and the fixtures that start the CA.
- **Keep the shared network and narrow the credentials.** A longer provisioner password and
  narrower provisioner claims. Nothing structural changes, and the reach stays as it is.
- **Keep the shared network and say so.** The cheapest, with the reach recorded as accepted
  in the service record.

## Leaning

A network of its own, since the consumers that need the CA are exactly the step-cli containers
and no app has to reach it. What would change it: the per-host network turns out to need a
change in every consumer's compose file, not only in `step_ca_cert`.
