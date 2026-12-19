---
id: ADR-0012
revision: 0
type: adr
title: Verifying backups actually land
short: Backup verification
solution: An hourly freshness check on every backup_agent host
summary: Something verifies every app's backups actually reach SeaweedFS, not just that the schedule ran.
topic: backup-recovery
status: accepted
---

# 0012. Verifying backups actually land

## Context

Something needs to verify every app's backups are actually landing in
SeaweedFS, not just that `backup_agent`'s schedule ran. A checker
centralized on `storage` was a real option: `cloud_sync` already holds
a bucket-wide read credential there, so a single checker would cost no
new privilege.

That option was rejected: a centralized checker would need cross-host
`hostvars` fact access to know what each app host is supposed to have
backed up recently — and those facts aren't populated under
`ansible-playbook deploy.yaml --limit <host>`, the partial-deploy
pattern this repo is built around elsewhere. A centralized checker
would silently stop covering hosts outside whatever `--limit` scope
last ran, with no obvious symptom until a real restore was needed.

## Decision

Run the freshness check per host instead: a `check-freshness.timer`/
`.service` (hourly, host-side, entirely outside the backup container)
on every `backup_agent` host, checking whether *every app on that
host* has a SeaweedFS object within `offsite_backup_freshness_hours`.

## Consequences

Needs no new credential — reuses each host's own already-scoped
SeaweedFS write key (read is strictly less access than that). A future
app added to an *existing* host needs zero new config for this; only a
genuinely new host running `backup_agent` needs a new
`secrets_registry.yaml` (renamed: `secret_catalog.yaml`) entry and `host_vars` key.

The cost: one stale app suppresses that whole host's push, and *which*
app is stale is only visible in that unit's own journal, not from
Uptime Kuma directly. See
`uptime-kuma.md` (removed; replaced by: [`gatus.md`](../topics/monitoring/gatus.md#the-backup-freshness-check))
for the exit-code/push mechanics this decision produced.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | 2026-09-21 | The first solution. | |
