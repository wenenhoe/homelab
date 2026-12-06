---
id: ADR-0127
revision: 0
type: adr
title: Public DNS lookups for certificate challenges
short: DNS-01 challenge lookups
solution: A pass rule above the direct-DNS deny, from the app hosts to the two public resolvers Caddy is configured with, with the resolver list defined once for the rule and for Caddy
summary: How Caddy's DNS-01 challenges reach the public resolvers they look zones and records up through, when the gateway denies direct DNS everywhere else.
topic: ingress-tls-pki
status: approved
narrows: ADR-0089
related: [ADR-0003, ADR-0089, ADR-0094]
relies_on:
  - adr: ADR-0089
    reason: "The direct-DNS deny, the sequence the rules take and the zone's Internet rule are written by its play, and this rule sits between them."
---

# 0127. Public DNS lookups for certificate challenges

## Problem

Caddy obtains every wildcard certificate by a DNS-01 challenge. To write the challenge record it has to find which public zone holds the name, and to continue it has to see the record published. Both are DNS queries to a public resolver. The gateway denies direct DNS from every zone with Internet access, so the queries have to be admitted by a rule that does not undo that deny for anything else.

## Context

- **What the challenge asks.** The record itself is written through the DNS provider's HTTPS API. Before that, the plugin asks for SOA records up the challenge name to find the zone, and later asks for the TXT record, through the resolvers the global issuer names: `resolvers 1.1.1.1 8.8.8.8` (`ansible/roles/caddy/templates/Caddyfile.j2`). A query is UDP first and TCP when that fails.
- **Who asks.** Caddy runs on every app host (`managed_hosts`), and each host holds its own wildcard certificates. Addresses are static and derived from the VMID, so a source address names a host ([`vm-provisioning.md`](../../topics/infra/vm-provisioning.md#vmid--vlan--ip-scheme)).
- **What the gateway denies.** [ADR 0089 (OPNsense configuration)](../0089-how-the-opnsense-gateway-is-configured/revision-000.md) has the play deny direct DNS (53 and 853) out of the VLANs except to the gateway. The rule is `opnsense_gateway_rule_names.direct_dns` at sequence 150, after the zone's service rules (from 100) and before the declared flows (from 200), so a flow cannot be an exception to it (`ansible/roles/opnsense_gateway/defaults/main.yaml`).
- **Why the gateway is not the resolver.** The gateway's Unbound forwards `lan_domain` and each host's `caddy_domain` to the internal BIND9 servers ([`opnsense-gateway.md`](../../topics/infra/tofu/opnsense-gateway.md)), while the DNS provider holds only the public `main_domain` zone. An SOA lookup for `lan_domain` through the gateway names the internal BIND9 server, and through a public resolver names no zone there, so a zone lookup through the gateway finds the internal zone, not the one the record has to be written in.
- **What the challenge needs.** With nothing but this rule changed, a wildcard challenge through the two public resolvers completes: port 53 over UDP and TCP to those two addresses, with the provider's HTTPS API, is all it asks.
- **The check also has to wait.** A resolver caches a no-such-record answer for the zone's negative TTL, so a propagation check that starts before the provider serves the new record fails every later check of that challenge. The ACME issuer waits before its first check (`propagation_delay` in `Caddyfile.j2`).
- **The rest of the Internet rule is wide.** An Internet zone reaches everything outside the private ranges except direct DNS ([`opnsense-gateway.md`](../../topics/infra/tofu/opnsense-gateway.md#zone-policy)), so an app host already reaches these resolvers' HTTPS endpoints.

## Decision

Add one family of rules to the gateway play, between the zone service rules and the direct-DNS deny (sequence 120):

- pass, quick, TCP and UDP port 53;
- from an alias of the app hosts' addresses, taken from the inventory;
- to an alias of the challenge resolvers, the two addresses Caddy is configured with;
- on the interface of each zone that holds an app host.

Port 853 and every other destination stay denied. The resolver list is one variable, read by the Caddyfile's `resolvers` line and by the alias, so the rule admits what Caddy asks and nothing else.

The deny rule and its sequence stay as [ADR 0089](../0089-how-the-opnsense-gateway-is-configured/revision-000.md) decided. This record adds one exception and changes nothing else in that one.

## Alternatives considered

- **The gateway as Caddy's only resolver.** It keeps the deny whole, but its answers for the internal domains come from the internal zones, so the zone lookup lands on the wrong zone.
- **Delegating the challenge by CNAME to a name in the public zone (`dns_challenge_override_domain`).** It needs no firewall exception, but it adds a public record for each wildcard and a second moving part in Caddy, to avoid one narrow rule.
- **Admitting direct DNS to any resolver from the app hosts.** It restores the lookups but removes the deny for a compromised host, which could then use any resolver as a channel.
- **Admitting the two resolvers to the whole zone.** The zone holds hosts that run no Caddy, and an alias of the app hosts costs the same.

## Consequences

- An app host can query the two resolvers directly. It could already reach their HTTPS endpoints, so the rule adds a plain-DNS path to two named addresses, not a new reach.
- Changing a resolver is one variable, and the Caddy role and the play both read it.
- The `Internet zones` and `internet-wan` rows of [`opnsense-gateway.md`](../../topics/infra/tofu/opnsense-gateway.md#zone-policy) name this exception when it lands.

## Invariants

- Only the app hosts' addresses are admitted, only to the resolvers Caddy is configured with, and only on port 53. Port 853 and every other destination stay denied.
- The rule is written by the play and sits between the zone service rules and the direct-DNS deny, never by hand.
- The resolvers the rule admits and the resolvers Caddy asks are one variable.

## Non-goals

- Where the internal zones are served, or the DNS provider.
- DNS filtering, and the egress proxy of the default-deny zones.
- Alerting on a certificate that does not renew.

## Validation

The scheduled drift check shows the rule as declared, and the gateway play's policy tests pin its sequence, port, source and destination. [ADR 0094 (Network boundary checks)](../0094-showing-the-network-boundary-behaves-as-declared/revision-000.md)'s flow list holds no direct-DNS deny, since a deny needs a control that passes and no canary can pass one, so the canaries do not show that an outside resolver is refused. That a challenge passes is shown by the certificate Caddy obtains and by `caddy_cert_expiry`.

## Reconsideration triggers

- The gateway can answer the public zone lookup for the challenged names.
- Caddy or the DNS plugin stops using resolver lookups for a challenge.
- The egress proxy ([ADR 0116](../0116-internet-egress-for-hosts-in-default-deny-zones/revision-000.md)) is extended to carry DNS for these hosts.
