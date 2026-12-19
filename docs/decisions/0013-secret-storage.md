---
id: ADR-0013
revision: 1
type: adr
title: Secret storage
short: Secret storage
solution: OpenBao as a standing secrets store
summary: Where the repo's secrets and credentials live, and who and what can read them.
topic: secrets-store
status: accepted
former_ids: [ADR-0027]
---

# 0013. Secret storage

## Context

Revision 0
deferred a real secrets manager, caching credentials in files instead
as an interim approach — and named its own limits at the time:
no audit trail of who/what accessed a given credential, no
per-credential access control beyond file permissions. Two things
made that untenable as the repo grew:

- The file cache became unwieldy at scale as more secrets accumulated
  across more hosts and apps.
- Centralized rotation and audit weren't achievable within a flat file
  cache in practice, not just in principle —
  [0109](0109-cloud-credential-expiry.md) shows
  this directly: credential expiry needed a mix of native provider
  expiry and self-tracked cache-file timestamps, checked by a systemd
  user timer on `controller` — a workaround for the lack of any real
  lifecycle tracking, not a fix for it.

Separately: a standing concern about future AI-agent tooling (e.g.
Claude Code) having direct read access to a plaintext secrets cache on
disk, if such tooling were ever given file/repo access.

Ansible Vault and SOPS (with `age` as its typical backend) were both
considered and rejected for the same underlying reason: both are built
around encrypting secrets for safe git commit — SOPS especially, being
designed around exactly that GitOps pattern — and the goal here was to
avoid committing secret material to the repo at all, encrypted or not,
not just to avoid committing it in plaintext.

## Decision

Adopt OpenBao — a standing, network-reachable secrets store — instead
of any git-committed encrypted-file approach or a continued file
cache. See ADRs
[0018](0018-secrets-store-unsealing.md) through
[0026](0026-high-value-secret-read-alerts.md) and
[0111](0111-secrets-store-recovery.md) for the
implementation this decision was built from, in sequence.

## Consequences

Every secret this repo manages now depends on OpenBao being reachable
— a new operational dependency the file cache didn't have, addressed
by ADR 0111's bootstrap-secret split and
[`openbao-backup-restore.md`](../topics/security/openbao/backup-restore.md)'s backup
mechanism. Revision 0
is superseded by this decision. Implementation detail —
bootstrapping, auth, backup/restore, migration — lives in ADRs
0111 and 0018–0026 and the `openbao-*.md` topic docs, not repeated here.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 1 | 2026-09-21 | Chooses OpenBao as a standing secrets store in place of the flat-file cache. | The file cache became unwieldy as secrets grew, and it could give neither central rotation and audit nor per-credential access control. |
| 0 | 2026-09-21 | The first solution. | |
