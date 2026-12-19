---
id: ADR-0001
revision: 0
type: adr
title: Host configuration reproducible from the repo
short: Host config from repo
solution: Ansible playbooks and roles as the only way any host is configured
summary: Every host converges from what's checked into the repo, so a fresh host needs no manual setup.
topic: deployment-platform
status: accepted
---

# 0001. Host configuration reproducible from the repo

## Context

For the first week and a half of this repo, every host was configured
by hand: SSH in, run `docker compose up` directly, repeat per host.
That didn't scale as more hosts joined the fleet — there was no way to
guarantee two hosts had actually converged to the same state, and
every change meant a fresh round of manual commands typed out again on
each host, with nothing recording what had actually been run where.

## Decision

Adopt Ansible as the only way any host is configured or deployed —
playbooks and roles converge every host from what's checked into this
repo, not from whatever commands were last typed into an SSH session.

## Consequences

Every host's state is reproducible from git and re-runnable at will,
not dependent on one operator's memory of what they ran and in what
order. Adding a host is "declare it in inventory and run
`ansible-playbook`," not "remember every command already run on the
others and repeat them correctly." This is the same reproducibility
motivation behind
[ADR 0002 (Reverse-proxy config from repo)](0002-reverse-proxy-config-from-repo.md)'s move away from a
UI-configured reverse proxy, applied to host configuration as a whole
— see the main [`README.md`](../../README.md)'s stated invariant that
there's no manual step on a target host beyond running
`ansible-playbook`.

The cost: every change now goes through Ansible's execution model
(inventory, `hostvars`, task ordering, idempotency) instead of directly
editing a file over SSH — more to learn upfront, in exchange for never
having to reconstruct what state a host is actually in.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | 2026-09-21 | The first solution. | |
