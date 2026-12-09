---
id: ADR-0081
revision: 0
type: adr
title: Protecting on-site backup archives from the host that wrote them
short: On-site archive deletion
solution: Object Lock in compliance mode on the backup bucket, with lifecycle rules run by an admin and worker beside SeaweedFS removing superseded versions once their lock ends
summary: How an archive on `storage` survives a delete requested by the host that wrote it, and how the bucket still shrinks back to its retention window afterwards.
topic: backup-recovery
status: accepted
---

# 0081. Protecting on-site backup archives from the host that wrote them

## Problem

An archive that has landed on `storage` has to stay stored, readable and
unaltered for a fixed window, whatever the host that wrote it asks of
SeaweedFS afterwards. Once that window and the app's retention have both
passed, the archive has to be removed for real, so the bucket's size follows
retention and not the history of every archive ever written.

## Context

[`backup-threat-model.md`](../../topics/disaster-recovery/backup-threat-model.md)
bounds a compromised app host to its own prefix on SeaweedFS and accepts that
it can tamper with its own archives there. Deleting them is part of that: the
host's identity holds `Write`, `Read`, `List` and `Tagging` on its prefix
([`s3-identity.json.j2`](../../../docker/seaweedfs/configs/s3-identity.json.j2)),
and a delete is a write. The cloud copies do not have this property, because
`cloud_sync` only ever adds objects and each provider enforces its own lock and
lifecycle ([ADR 0010 (Offsite copy deletion)](../0010-preventing-homelab-side-deletion-of-offsite-copies/revision-000.md)).
The on-site copy is the first one a restore reads
([ADR 0079 (Backup archive authenticity)](../0079-knowing-a-backup-archive-came-from-its-host/revision-000.md)),
so it is the copy that should not be the weak one.

**Threat model.** The adversary is the one the threat model already names: a
compromised app host holding its SeaweedFS identity. It does not hold the
bucket-admin credential and has no path to `storage` itself, which stays out of
scope. The asset is the on-site archives it wrote before the compromise. The
attack path is a delete against its own prefix, by object name or by version.

Each `backup_agent` prunes by retention with a plain delete. On a
versioned bucket a plain delete adds a delete marker and keeps the data, so
nothing frees space unless something else removes superseded versions. The
bucket currently has versioning suspended, which makes the prune free space
([`backup.md`](../../topics/disaster-recovery/backup.md#bucket-creation)), and
also means no lock is possible: Object Lock needs versioning on.

Checked on the pinned SeaweedFS image, run with the same flags and identity
shapes as production:

- A backup identity can delete its own version by `VersionId` on a versioned
  bucket. Versioning alone protects nothing.
- With Object Lock and a default retention, every new object is stamped,
  multipart uploads from the scoped identity included. In compliance mode a
  delete by `VersionId` is refused for the backup identity and the bucket-admin
  identity alike, with or without the governance-bypass header. In governance
  mode the bucket-admin identity can delete with the bypass header.
- The backup identity cannot choose its own retention: a request that carries
  lock headers is refused. Once a version's lock has ended it can delete it
  again.
- A lifecycle rule is accepted and stored. The `s3_lifecycle` job, run by
  `weed worker` against `weed admin`, leaves versions still under a lock
  untouched, removes noncurrent versions and a delete marker with nothing behind
  it, and runs daily or on demand through the admin API. Against a one-day
  compliance default and a one-day noncurrent rule, with the clock moved forward,
  it removed nothing early and a current version was never touched. A marker left
  by a removal goes on the next run.
- The clients behave as they do without a lock: the minio SDK's multipart upload
  takes the default retention, and after a prune a listing and `rclone` 1.75.0
  show only the remaining archives. `docker-volume-backup` v2.51.0 prunes by
  leaving delete markers and removing no version, and a pruned archive becomes
  noncurrent at its delete marker's time, not at its write time. It refuses to
  prune every archive it holds.
- The filer HTTP API deletes a version that is still locked. The lock is
  enforced by the S3 layer only.
- `amazon.aws.s3_bucket` creates a bucket with Object Lock and a default
  retention and is idempotent on it. It refuses to enable Object Lock on an
  existing bucket, although the S3 call works on one and a bucket converted that
  way is then handled as if created with the lock.
- A listing as the backup identity returns current objects only. `rclone copy`
  copies every listed object a target lacks, so an app's on-site retention that
  outlasts a target's delete-after would be copied back after it expired there
  ([`cloud-sync.md`](../../topics/disaster-recovery/cloud-sync.md)).

Checked under Docker 29.9.3 and Compose 5.7.1, with the pinned images:

- An admin and a worker with `network_mode: service:seaweedfs` start under the
  server's `cap_drop: [ALL]` and `no-new-privileges`. The image's entrypoint
  drops privilege with `su-exec`, which stops at `setgroups: Operation not
  permitted` unless `CHOWN`, `SETGID` and `SETUID` are kept, as the server keeps
  them. The admin listens on `127.0.0.1` only, on four ports, and a container on
  the server's network refused all four while reaching the S3, filer and master
  ports.
- A container joined with `network_mode: service:` keeps the namespace of the
  server container it started beside. A restart of the server in place left both
  `Up` in the dead namespace, never reconnecting, until restarted themselves.
  Under a shell wrapper that exits when `localhost:9333/cluster/status` stops
  answering, both restarted within a minute and the worker reconnected.
- With a worker connected, the master's own vacuum sweep is switched off and the
  worker's `vacuum` job takes over; the sweep returns about half a minute after
  the worker disconnects.
- `storage`'s disk is 128 GB ([`tofu/main.tf`](../../../tofu/main.tf)) and the
  largest archives are Minecraft's, about 1.7 GiB a day. The prune already holds
  the bucket to the retention window, so the lifecycle adds the days between a
  prune and the removal.

## Decision

- **Lock the bucket.** The backup bucket has versioning enabled and Object Lock
  enabled, with a default retention in compliance mode. The window is
  `backup_defaults.retention_days` ([ADR 0068 (Backup defaults)](../0068-where-per-app-backup-settings-get-their-defaults/revision-000.md)),
  so an archive is
  locked for as long as the shared retention says it is kept. An app cannot ask
  for a shorter retention than the window.
- **Leave pruning as it is.** `backup_agent` still prunes by each app's own
  retention with a plain delete. That makes the archive a noncurrent version
  behind a delete marker. It is not removed yet.
- **Expire what was pruned.** Bucket-wide lifecycle rules remove a noncurrent
  version one day after it became noncurrent, remove a delete marker with
  nothing behind it, and abort an incomplete multipart upload after one day. The
  lifecycle job skips a version whose lock has not ended, so an archive is
  removed only after both its prune and its lock are over. Stored data is
  therefore about the retention window plus two days; the marker's own removal
  takes one more daily run and frees nothing. An archive's `.sig`
  ([ADR 0079](../0079-knowing-a-backup-archive-came-from-its-host/revision-000.md))
  is pruned by the signing unit once its archive is no longer listed, and then
  expires by the same rules, so a signature is locked from its upload and removed
  after its own prune and lock.
- **Run the jobs beside SeaweedFS.** An admin server and a worker restricted to
  `s3_lifecycle,vacuum` run next to the all-in-one server in the SeaweedFS
  stack, in its network namespace (`network_mode: service:seaweedfs`), so the
  admin's loopback listener is the boundary. The admin API is never routed
  through Caddy and is not reachable from outside the stack. The worker's vacuum job replaces the master's sweep.
  Both keep the server's capability set (`cap_drop: [ALL]`, with `CHOWN`,
  `SETGID` and `SETUID` added back) and each runs under a wrapper that exits when
  the master stops answering on localhost, so the restart policy rejoins the
  server's current namespace after the server restarts in place.
- **Notice a stopped worker.** A check on `storage` pushes its heartbeat to
  Gatus only while no version has been noncurrent for more than two days,
  counted from its delete marker's time, so a stopped worker shows as silence
  ([ADR 0072 (Job heartbeats)](../0072-detecting-scheduled-jobs-that-stop-running/revision-000.md)).
  Two days is the rule's one day and a daily run, and the lock has ended by then
  because no app's retention is shorter than the window.
- **Notice a filling volume.** A second heartbeat of the same kind is withheld
  while the data volume's free space is below a threshold kept in the repository.
- **Convert once, then declare.** The existing bucket is converted in place by
  one runbook step through the S3 API: versioning back on, then the lock and the
  default retention. A rebuilt `storage` host takes the module's create path.
  After either, `seaweedfs_bucket` declares the state and is idempotent on it.
  Archives written before the conversion carry no lock and age out as they do
  now. The conversion waits until the volume has free space for four days of every
  app's archives, the two the lifecycle adds and the two a stopped worker goes
  unnoticed, which the operator measures on the live bucket first.
- **Identities do not change.** Backup identities gain no action that sets
  retention or bypasses it, and the bucket-admin identity stays bucket-scoped.

## Alternatives considered

- **Governance mode.** It lets the bucket-admin identity delete with the bypass
  header, and that credential is held for bucket administration. Compliance
  binds every S3 identity, the administrator's included, which is the point of
  the lock. The cost is that nobody can shorten or remove a locked archive over
  S3 before its window ends.
- **Versioning without a lock.** The writer's identity deletes its own version
  by `VersionId`, so it protects only against a plain delete.
- **A timer on `storage` that deletes noncurrent versions.** It needs no extra
  processes and works with the lock, since it can only remove versions whose lock
  has ended. It loses because it is a hand-written deleter holding the
  bucket-admin credential on the storage host, doing what the lifecycle job
  already does. It stays the fallback if the job proves unreliable.
- **Lifecycle `Expiration` instead of the agents' prune.** It would move retention
  from each app's `backup:` block to one bucket-wide rule and lose the per-app
  retention ADR 0068 defines.
- **Leaving it as accepted residual risk.** The cloud copies cover the loss, but
  the first restore source would stay deletable by the host that wrote it.

## Consequences

- The lock is an S3-layer control. The filer API and `weed shell` bypass it, so
  it holds against a holder of an S3 credential, not against a user of the filer
  UI behind Tinyauth or a compromised `storage` host, which the threat model
  leaves out of scope. Limiting the filer route to read methods would close the
  first of those and is not decided here.
- Compliance cannot be undone for an object that already has it. Lowering the
  default retention affects only later uploads. The relief for an archive that
  must go early is a delete through the filer by the operator.
- A compromised host can still write new objects, and while the window lasts it
  cannot remove them over S3. It can fill the volume with them. This is a
  denial of space on `storage`, which the operator clears through the filer.
- Writing a rogue newer archive is not addressed here; ADR 0079 covers it.
- The stack gains two long-lived processes, each under a wrapper, and the vacuum
  schedule moves to the worker's job. A stopped worker means no lifecycle removal, while the master's
  sweep resumes.
- `amazon.aws` has no lifecycle module, so the rules are declared with
  `community.aws.s3_lifecycle`.
- [`backup.md`](../../topics/disaster-recovery/backup.md) and
  [`backup-threat-model.md`](../../topics/disaster-recovery/backup-threat-model.md)
  describe the lock and the narrowed residual risk.

## Invariants

- No S3 identity, including the bucket-admin identity, can remove or shorten an
  archive version before its lock ends.
- No backup identity holds an action that sets retention or bypasses it.
- An archive's data is removed only after it has been pruned and its lock has
  ended, and so is its signature's.
- The admin API of the SeaweedFS stack is not routed through Caddy.
- No app's retention is shorter than the lock window.

## Non-goals

- Archives written after a compromise, which ADR 0079 addresses.
- The filer API, `weed shell` and the `storage` host.
- The cloud copies, whose lock and lifecycle stay provider-native.
- Which retention the apps use. The window follows `backup_defaults` and is not
  chosen here.

## Validation

The Molecule scenarios of `seaweedfs_bucket` ([`molecule-testing.md`](../../topics/testing/molecule-testing.md))
show a delete of a fresh archive by `VersionId` refused for the writing host and
the bucket-admin identity, the lifecycle job removing what was pruned and
unlocked, a pruned archive's `.sig` and an orphaned marker but not a locked
version, each check withholding its heartbeat and sending it again, and the
admin and worker rejoining after the server restarts in place. A unit test over
`backup_plan` fails when an app's retention is below the lock window.

## Reconsideration triggers

- The lifecycle job fails to remove superseded versions after an image upgrade.
  The timer is then the fallback.
- SeaweedFS enforces the lock at the filer layer.
- A backup identity is given an action that sets or bypasses retention.
- The largest app's archive grows past what the volume holds for the window plus
  two days.
