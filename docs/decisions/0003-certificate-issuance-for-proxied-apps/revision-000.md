---
id: ADR-0003
revision: 0
type: adr
title: Certificate issuance for proxied apps
short: Proxied-app certificates
solution: One wildcard certificate per host (tinyauth a deliberate exception)
summary: How Caddy-proxied apps get TLS certificates, and whether each app hostname is exposed in public Certificate Transparency logs.
topic: ingress-tls-pki
status: superseded
superseded_by: 1
---

# 0003. Certificate issuance for proxied apps

## Decision

Route apps through one wildcard vhost per host by default, matched by
`@app host app.{{ caddy_domain }}` + `handle` blocks inside it (see
[`caddy.md`](../../topics/services/caddy.md)), rather than a separate site block and cert
per app.
