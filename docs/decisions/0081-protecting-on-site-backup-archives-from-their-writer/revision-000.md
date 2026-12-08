---
id: ADR-0081
revision: 0
type: adr
title: Protecting on-site backup archives from the host that wrote them
short: On-site archive deletion
solution: Object Lock in compliance mode on the backup bucket, with lifecycle rules run by an admin and worker beside SeaweedFS removing superseded versions once their lock ends
summary: How an archive on `storage` survives a delete requested by the host that wrote it, and how the bucket still shrinks back to its retention window afterwards.
topic: backup-recovery
status: approved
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

Checked on the pinned SeaweedFS image, in a throwaway server run with the same
flags and the same identity shapes as production:

- A backup identity can delete its own version by `VersionId` on a versioned
  bucket. Versioning alone protects nothing.
- A bucket with Object Lock and a default retention stamps every new object,
  including a multipart upload from the scoped identity. In compliance mode a
  delete by `VersionId` is refused for the backup identity and for the
  bucket-admin identity alike, with or without the governance-bypass header. In
  governance mode the bucket-admin identity can delete with the bypass header.
- The backup identity cannot choose its own retention on upload: a request that
  carries lock headers is refused. Its uploads take the bucket default.
- Once a version's lock has ended, the backup identity can delete it again.
- A lifecycle rule is accepted and stored. Its `s3_lifecycle` job, run by
  `weed worker` against `weed admin`, removed noncurrent versions down to a rule's
  count, left versions still under a lock untouched, and removed a delete marker
  that had nothing behind it. The job runs once a day by default and can be run
  on demand through the admin API.
- The day-based rule removes what it should and no earlier. On a bucket with a
  one-day compliance default and a one-day noncurrent rule, with the clock moved
  forward in steps, a run at the start and a run twelve hours on removed nothing.
  At twenty-five hours a version superseded at the start, and a version behind a
  delete marker, were removed, and an incomplete multipart upload was aborted. A
  version superseded at twelve hours was still there at twenty-five and gone at
  thirty-seven. The delete marker left alone by that removal went on the next run
  and a current version was never touched.
- The clients behave as they do without a lock. A multipart upload from the
  minio Python SDK as the backup identity took the default retention. A bulk
  delete of the oldest archive left a marker, after which a listing, `rclone lsf
  --max-age`, `rclone lsjson` and `rclone copy` 1.75.0 showed only the remaining
  archives, and the same name could be written again.
- The admin binds its HTTP and gRPC ports to loopback only. A worker started
  with `-jobType=s3_lifecycle,vacuum` in the same network namespace as the
  server connected over loopback and registered those two jobs. A peer namespace
  on the same subnet reached the S3, filer and master ports and was refused on
  the admin's two.
- With a worker connected, the master's own vacuum sweep is switched off and the
  worker's `vacuum` job takes over; the master's sweep comes back about half a
  minute after the worker disconnects. A worker started with only
  `s3_lifecycle,vacuum` registers only those two jobs.
- The filer HTTP API deletes a version that is still locked. The lock is
  enforced by the S3 layer only.
- `amazon.aws.s3_bucket` creates a bucket with Object Lock and a default
  retention, is idempotent on it, and changes the default retention in place. It
  refuses to enable Object Lock on an existing bucket, although the S3 call
  itself works on one and a bucket converted that way is then handled by the
  module as if it had been created with the lock.
- A listing as the backup identity returns current objects only, not superseded
  versions or delete markers. `rclone copy`, which `cloud_sync` runs with no age
  filter, copies every object it lists that the target lacks, so an app's on-site
  retention that outlasts a target's delete-after would be copied back to that
  target after it expired there
  ([`cloud-sync.md`](../../topics/disaster-recovery/cloud-sync.md)).

Checked under Docker 29.9.3 and Compose 5.7.1, with the pinned images and the
server's own flags:

- An admin and a worker with `network_mode: service:seaweedfs` start beside the
  server under its `cap_drop: [ALL]` and `no-new-privileges`, reach its master and
  filer on localhost, and the worker registers `s3_lifecycle` and `vacuum`. The
  image's entrypoint drops privilege with `su-exec`, which stops at `setgroups:
  Operation not permitted` unless `CHOWN`, `SETGID` and `SETUID` are kept, as the
  server keeps them. The admin listens on `127.0.0.1` only, on its HTTP and gRPC
  ports and on the two compatibility listeners (12535, 22535, 23646, 33646). A
  container on the server's network refused all four by the server's address and
  reached its S3, filer and master ports.
- A container joined with `network_mode: service:` keeps the namespace of the
  server container it started beside. `docker compose up -d` after the server was
  recreated started the admin and worker again in the new one. A restart of the
  server in place (a crash, its restart policy, `docker restart`) did not: both
  stayed `Up` in the dead namespace, retrying the master and never reconnecting,
  until they were restarted themselves. Run under a shell wrapper that exits when
  `localhost:9333/cluster/status` stops answering, both restarted once on their
  own within a minute of the server's restart and the worker reconnected.
- `docker-volume-backup` v2.51.0, the pinned image, uploaded as a backup identity
  to a bucket with versioning and a one-day compliance default. Its prune
  ("Pruned 4 out of 5 backups") left delete markers and removed no version. A
  listing as that identity showed the newest archive only, and a delete of an
  older version by `VersionId` was refused for it and for the bucket-admin
  identity. The tool refuses to prune every archive it holds, so the run used a
  negative `BACKUP_PRUNING_LEEWAY` to put the older ones past the deadline.
  rclone 1.76, the pinned `cloud_sync` image, listed that prefix with and without
  `--max-age`, copied the archive, and a second `copy --immutable` changed nothing.
- A pruned archive became noncurrent at its delete marker's time, which is its
  app's retention after the write and not the write time the version carries.
- `storage`'s disk is 128 GB ([`tofu/main.tf`](../../../tofu/main.tf)) and the
  largest archives are Minecraft's, about 1.7 GiB a day. The prune already holds
  the bucket to the retention window, so the lifecycle adds the days between a
  prune and the removal. How full the live volume is stays in the host and not in
  this repository.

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
- `amazon.aws` 11.5.0 has no lifecycle module. The rules need a collection that
  provides one or a direct API call.
- [`backup.md`](../../topics/disaster-recovery/backup.md) and
  [`backup-threat-model.md`](../../topics/disaster-recovery/backup-threat-model.md)
  describe the lock, and the accepted residual risk narrows, when this lands. The
  Molecule probe that asserts a plain delete leaves no marker changes with it.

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

- Extend the `identity_scoping` scenario: a scoped identity's delete of a freshly
  written archive by `VersionId` is refused, and so is the bucket-admin
  identity's.
- A Molecule scenario drives the lifecycle job on demand through the admin API
  against a target with a short explicit retention, and asserts that an expired
  superseded version and an orphaned marker are removed and a locked one is not.
  A count-based rule stands in for the day count there, since a day cannot
  elapse in a test. The scenario includes an archive's `.sig`, pruned by the
  signing unit, and asserts it is removed on the same terms.
- A unit test over `backup_plan` fails when an app's retention is below the lock
  window.
- A Molecule scenario stops the worker and shows the first heartbeat withheld,
  and one that takes the volume's free space below the threshold shows the second
  withheld; each is sent again once the cause is gone.
- A Molecule scenario on the SeaweedFS target restarts the server in place and
  shows the admin and worker rejoin it without anyone starting them.
- The `backup_agent` and `cloud_sync` scenarios run against a target created the
  way production will be, with versioning and the lock on.

## Reconsideration triggers

- The lifecycle job fails to remove superseded versions after an image upgrade.
  The timer is then the fallback.
- SeaweedFS enforces the lock at the filer layer.
- A backup identity is given an action that sets or bypasses retention.
- The largest app's archive grows past what the volume holds for the window plus
  two days.
