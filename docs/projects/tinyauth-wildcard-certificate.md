---
id: PROJ-tinyauth-wildcard-certificate
title: "Tinyauth wildcard certificate"
type: project
status: building
blocked: false
summary: "Serve Tinyauth's lab domain from a wildcard site block, so its hostname stops being logged individually to public Certificate Transparency logs, then accept the decision."
decision: ADR-0003/1
allowed_paths:
  - ansible/roles/caddy/templates/Caddyfile.j2
  - ansible/roles/caddy/meta/argument_specs.yml
  - ansible/roles/caddy/molecule/**
  - ansible/inventory/group_vars/all/app_catalog.yaml
  - docs/topics/services/caddy.md
  - docs/topics/records/caddy.md
  - docs/architecture/reverse-proxy-and-dns.md
---

# Tinyauth wildcard certificate

Puts [ADR 0003 revision 1 (Proxied-app certificates)](../decisions/0003-certificate-issuance-for-proxied-apps/revision-001.md)
into practice. The change is one site block in one template, so it is one stage.

## Scope

- The `tinyauth` site block in `ansible/roles/caddy/templates/Caddyfile.j2`: its address becomes
  `*.{{ lan_domain }}`, with a `handle` for `tinyauth_host` and the same `Access Denied` 403 fallback as the
  per-host wildcard vhost.
- The Caddy role's Molecule scenarios and the comments and argument descriptions that describe the old exact-name
  block: the `tinyauth` entry in `ansible/inventory/group_vars/all/app_catalog.yaml`, `meta/argument_specs.yml`.
- The topic docs that describe the behaviour: [`caddy.md`](../topics/services/caddy.md), the Caddy service record
  and the reverse-proxy architecture page.

Not in: the per-host `*.{{ caddy_domain }}` vhosts, `caddy_domain`'s scoping, the DNS zones, and the DigitalOcean
credential, none of which change.

## Decision

[ADR 0003 revision 1 (Proxied-app certificates)](../decisions/0003-certificate-issuance-for-proxied-apps/revision-001.md),
`approved`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Wildcard site block | Done | `Caddyfile.j2` renders `*.{{ lan_domain }}` with a `handle` for Tinyauth's host and a 403 fallback on the host that runs Tinyauth, and no exact-name block; the `caddy` `default` scenario asserts the block, the 403 for another name under `lan_domain` and the 502 for Tinyauth's own host, and passes its idempotence check; the topic docs and comments describe it |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] On the host that runs Tinyauth, a name under `lan_domain` other than `tinyauth_host` answers 403, and
      `tinyauth_host` still proxies to Tinyauth.
- [ ] Hosts that do not run Tinyauth render no `lan_domain` site block, and their `forward_auth` still reaches
      Tinyauth.
- [ ] After a deploy, `crt.sh` lists a `*.lan.<main_domain>` certificate and no new certificate naming the Tinyauth
      host.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** `caddy_domain` scoping, the DNS zones in `host_vars`, and the DigitalOcean secret.
- **Relevant files and interfaces:** `ansible/roles/caddy/templates/Caddyfile.j2`; the `tinyauth_forwarder` snippet
  that other hosts' vhosts import.
- **Required checks:** the Caddy Molecule scenarios, including idempotence, and `pre-commit run --all-files`.

## Risks

- The exact-name certificate Caddy already holds for Tinyauth's host stays in its storage until it expires or the
  `data` volume is rebuilt; it is unused after the change.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
