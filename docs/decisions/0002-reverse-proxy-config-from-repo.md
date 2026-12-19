---
id: ADR-0002
revision: 0
type: adr
title: Reverse-proxy configuration reproducible from the repo
short: Reverse-proxy config from repo
solution: Caddy, configured by a checked-in Caddyfile
summary: Proxy routes, TLS, and access rules live in a checked-in file, not a UI-backed database, so a rebuilt proxy needs no manual setup.
topic: ingress-tls-pki
status: accepted
---

# 0002. Reverse-proxy configuration reproducible from the repo

## Context

The very first reverse-proxy setup (`feat: Add caddy reverse proxy for
play server`, June 16) used Nginx Proxy Manager (npm) for every other
service host. npm's routes, TLS config, and access rules are configured
through its own web UI, backed by its own database — there is no
config file to check into this repo. That's incompatible with this
repo's core premise (see the main [`README.md`](../../README.md)):
every host's config is generated and converged by Ansible, with no
manual step beyond `ansible-playbook`. An npm-fronted host's actual
routing config exists only in that host's npm database, invisible to
git, to code review, and to Ansible.

## Decision

Replace npm with Caddy everywhere, configured entirely through a
`Caddyfile` (later templated via Jinja — see
[`caddy.md`](../topics/services/caddy.md)) checked into this repo like every other
config.

## Consequences

Every route, TLS issuer, and access rule is now version-controlled,
diffable in a PR, and reproducible from a fresh host with no manual
UI setup — the same property this repo already wanted for everything
else. The cost: no web UI for ad hoc changes; every new route is a
`Caddyfile`/`app_registry` change and a redeploy, not a few clicks.
That's the trade this repo consistently makes elsewhere too (see
[`adding-an-app.md`](../topics/deploy/adding-an-app.md)).

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | 2026-09-21 | The first solution. | |
