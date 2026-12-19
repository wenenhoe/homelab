---
id: ADR-0003
revision: 1
type: adr
title: Certificate issuance for proxied apps
short: Proxied-app certificates
solution: One wildcard certificate per host with no exception, including tinyauth's own lab domain
summary: How Caddy-proxied apps get TLS certificates, and whether each app hostname is exposed in public Certificate Transparency logs.
topic: ingress-tls-pki
status: accepted
---

# 0003. Certificate issuance for proxied apps

## Context

Revision 0 routes apps through one
wildcard vhost per host so no app hostname is individually logged to public
Certificate Transparency logs. `tinyauth` was the one exception, and it is
not excluded by convention or a leftover migration: it lives at a different
domain level. Every other app's `handle`
block matches `{{ route.host }}.{{ caddy_domain }}`, and `caddy_domain`
is **host-scoped** (e.g. `security`'s is `sec.{{ lan_domain }}`,
confirmed in that role's own Molecule fixtures). `tinyauth_forwarder`'s
`forward_auth` target, and `tinyauth`'s own site block, both use
`{{ tinyauth_host }}.{{ lan_domain }}` — one level up, shared across
every host in the fleet, not scoped to whichever host happens to be
rendering its own Caddyfile. `*.{{ caddy_domain }}`'s wildcard cert
genuinely cannot cover `tinyauth.{{ lan_domain }}`; these are different
certificate scopes, and folding `tinyauth` into any one host's existing
wildcard vhost is not possible.

Closing the CT-log exposure means requesting a *second* wildcard — `*.{{ lan_domain }}` — rather
than putting `tinyauth` inside an existing one. `lan_domain`
(`lan.{{ main_domain }}`) has exactly one inhabitant today
(`tinyauth`); nothing else in this repo's `app_catalog.yaml` or
inventory serves HTTP at that level rather than under some host's
`caddy_domain`. The only other names at `lan_domain` level are in the
`security` host's BIND9 zone (`host_vars/security.yaml`): `sso`, a CNAME
to the host that serves `tinyauth`, and `ns1`, an A record for
`127.0.0.1` that never reaches Caddy. `*.{{ lan_domain }}` and
`*.{{ caddy_domain }}` (`*.sec.lan…`, `*.svc.lan…`) cover different
label depths, so neither wildcard matches a name of the other.

`tinyauth` runs on one host, so one host's Caddy requests the new
certificate. The DigitalOcean zone is the single flat `main_domain` zone:
`lan.` and each host's label are plain names inside it, with no delegation,
and the existing wildcards' challenge records
(`_acme-challenge.<host>.lan.{{ main_domain }}`) live in it. The new
challenge record, `_acme-challenge.lan.{{ main_domain }}`, is one label
shallower in the same zone, so the same token and plugin write it. The
zone's CAA record, `*.{{ main_domain }} issuewild "letsencrypt.org"`,
already permits Let's Encrypt to issue a wildcard there.

## Decision

Change `tinyauth`'s Caddyfile site-block address from
`{{ tinyauth_host }}.{{ lan_domain }}` to `*.{{ lan_domain }}`,
matched the same way the per-host wildcard vhosts already are, with
`tinyauth`'s own hostname handled via the same `handle`-block pattern
inside it, followed by the same `handle` fallback the per-host wildcard
vhost has (`respond "Access Denied" 403`), so a name that matches the
wildcard but is not `tinyauth`'s is refused rather than proxied. This requests one wildcard cert for `*.{{ lan_domain }}`
instead of an exact-name cert for `tinyauth.{{ lan_domain }}`, closing
the CT-log exposure the same way per-host wildcards do for every other
app, without touching `caddy_domain`'s per-host scoping.

## Consequences

- `tinyauth`'s hostname stops being individually logged to public CT
  logs, closing the gap in full.
- A future app that needs a `lan_domain`-level hostname needs its own
  `handle` block in this site block, or a revisit of this Decision; until
  then the 403 fallback refuses it loudly.
- The exact-name certificate Caddy already held for `tinyauth` stays in its
  storage until it expires or the `data` volume is rebuilt, unused.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 1 | 2026-09-21 | Gives tinyauth's own lab domain a wildcard certificate too, so no app is an exception. | tinyauth's name sits one domain level above every host's wildcard, so it was the one app logged to public Certificate Transparency logs. |
| 0 | 2026-09-21 | The first solution. | |
