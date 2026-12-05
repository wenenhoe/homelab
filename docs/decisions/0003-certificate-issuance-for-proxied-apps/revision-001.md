---
id: ADR-0003
revision: 1
type: adr
title: Certificate issuance for proxied apps
short: Proxied-app certificates
solution: One wildcard certificate per host with no exception, including tinyauth's own lab domain
summary: How Caddy-proxied apps get TLS certificates, and whether each app hostname is exposed in public Certificate Transparency logs.
topic: ingress-tls-pki
status: approved
supersedes: 0
---

# A second wildcard cert for tinyauth's own domain, closing its CT-log exposure

## Context

[ADR 0003 (Proxied-app certificates)](revision-000.md) flags its own
`tinyauth` exception as "worth revisiting as a deliberate follow-up" —
folding `tinyauth` into the same per-host wildcard vhost everything
else uses, to close the one remaining CT-log exposure that ADR's
wildcard-by-default reasoning was meant to close entirely.

Checked against the actual template
(`ansible/roles/caddy/templates/Caddyfile.j2`) and `app_catalog.yaml`'s
own comment on the entry: `tinyauth` isn't excluded by convention or
left over from an unfinished migration — it's excluded because it
lives at a genuinely different domain level. Every other app's `handle`
block matches `{{ route.host }}.{{ caddy_domain }}`, and `caddy_domain`
is **host-scoped** (e.g. `security`'s is `sec.{{ lan_domain }}`,
confirmed in that role's own Molecule fixtures). `tinyauth_forwarder`'s
`forward_auth` target, and `tinyauth`'s own site block, both use
`{{ tinyauth_host }}.{{ lan_domain }}` — one level up, shared across
every host in the fleet, not scoped to whichever host happens to be
rendering its own Caddyfile. `*.{{ caddy_domain }}`'s wildcard cert
genuinely cannot cover `tinyauth.{{ lan_domain }}`; these are different
certificate scopes, not a stylistic inconsistency. ADR 0003's "worth
revisiting" framing undersold this — folding `tinyauth` into any one
host's existing wildcard vhost was never actually on the table.

The CT-log exposure ADR 0003 cares about is still real, though: closing
it means requesting a *second* wildcard — `*.{{ lan_domain }}` — rather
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
instead of an exact-name cert for `tinyauth.{{ lan_domain }}` — closing
the CT-log exposure the same way per-host wildcards already do for
every other app, without touching `caddy_domain`'s per-host scoping at
all.

## Consequences

- `tinyauth`'s hostname stops being individually logged to public CT
  logs, closing ADR 0003's originally-stated gap in full.
- `app_catalog.yaml`'s comment on the `tinyauth` entry
  ("isn't routed through the `*.{{ caddy_domain }}` wildcard vhost...")
  needs updating once this lands — it's still accurate about *why*
  (different domain level) but the routing mechanism it describes
  changes.
- A future app that needs a `lan_domain`-level hostname needs its own
  `handle` block in this site block, or a revisit of this Decision; until
  then the 403 fallback refuses it loudly.
- Once this lands, ADR 0003's Consequences section should be updated
  to point here rather than still reading as an open thread.
