---
id: ADR-0079
revision: 0
type: adr
title: Knowing a backup archive came from its host
short: Backup archive authenticity
solution: A detached signature per archive from a per-host key, checked at restore against public keys pinned in the repository
summary: How a restore shows that the archive it is about to apply was written by the host it claims to be from, whoever else can write to the places archives are kept.
topic: backup-recovery
status: approved
---

# 0079. Knowing a backup archive came from its host

## Problem

A restore applies an archive to a host's volumes. The archive is encrypted to
a public key and found by name. Neither says who wrote it: the key is on every
backup host and in the repository, and a name is typed by whoever uploads the
object.

What has to be true: a restore applies an archive only if it is shown to have
been written for that host by something holding that host's key, and an object
that lacks that proof is refused and reported, not skipped for an older one.

## Context

Archives pass through three places before a restore reads them
([`backup.md`](../../topics/disaster-recovery/backup.md),
[`cloud-sync.md`](../../topics/disaster-recovery/cloud-sync.md)):

- Each app host's `backup_agent` uploads to its own prefix on SeaweedFS with an
  identity scoped to that prefix.
- `cloud_sync` on `storage` copies those objects, with `rclone copy`, to R2, B2
  and OCI.
- `ansible/scripts/restore_all.py` lists SeaweedFS first and then each cloud
  target, picks the object with the newest timestamp in its name, downloads it
  and decrypts it with the private key on the controller. A single-app restore
  runs the same way through `restore.yaml`.

Decrypting shows only that the file was encrypted to the backup public key,
which is published. The timestamp is part of the file name. The restore
therefore trusts whatever sits under the prefix, and the cloud copy is the one
read when `storage` is gone.

[`backup-threat-model.md`](../../topics/disaster-recovery/backup-threat-model.md)
bounds a compromised app host to its own archives and leaves a compromised
`storage` host and a network attacker out of scope. A restore reads the cloud
copy in the case where `storage` is the host that was lost, and a cloud account
credential is a different thing from a host.

**Threat model.** The adversary has a write path to a place archives are kept,
a SeaweedFS or cloud credential, the relay on `storage`, or the provider's
account, and does not hold a host's signing key or root on that host. The asset
is the state a restore writes: the volumes of `step-ca`, `lldap`, `tinyauth` and
the rest, which hold the lab's CA, accounts and sessions. The attack path is an
object named with a newer timestamp than the genuine ones, encrypted to the
public key; the next restore selects it, decrypts it and applies it. Out of
scope: root on the host that signs, which can sign anything its agent could
back up (the threat model's accepted residual risk), and deleting the newest
genuine archives so that an older, genuine one is restored.

OpenSSH signatures suit this because every backup host and the controller
already have `ssh-keygen`. Checked with OpenSSH 9.6 on a throwaway key pair:

- A signature made with `ssh-keygen -Y sign -n homelab-backup` verifies against
  an `allowed_signers` line for the same principal and fails for another
  principal's key, for the archive altered by one byte, for another namespace,
  for a key that is not listed and for a missing signature file.
- A listed key can carry `valid-before=`, and `-Overify-time=` makes a
  retired key verify only for what it signed before its cutoff.

Checked on a bucket with versioning and a compliance default, with the pinned
images:

- A host's own identity downloaded an archive `backup_agent` had uploaded,
  byte for byte (its ETag was the MD5 of the bytes), signed that file, and
  uploaded the `.sig` beside it under its `Write` action. No second copy of the
  archive is kept on the host beyond the download. Signing the same bytes twice
  with one key gave the same file, so a `.sig` written again does not trip
  `rclone copy --immutable`.
- The agent logs `Uploaded a copy of backup` with the object's name and
  `storage=S3` for each object it sends to S3, and nothing else it logs carries
  that text. The log is readable by root on the host and not writable from
  outside it. A bucket with versioning lists a second upload under one name as an
  older version of it (`-vYYYY-MM-DD-HHMMSS-mmm` added before the extension, with `--s3-versions`).
- The agent container mounts the volumes it backs up, the public key and
  `conf.d` and nothing else ([`compose.yaml.j2`](../../../docker/backup-agent/compose.yaml.j2)),
  so a root-only key kept outside those is not visible in it.
- `cloud_sync` runs `rclone copy --immutable` on a whole prefix with no name
  filter ([`run.sh.j2`](../../../ansible/roles/cloud_sync/templates/run.sh.j2)),
  so a `.sig` travels with its archive. R2 and B2 apply one lock and one
  delete-after to every object in the bucket and OCI's rules are bucket-wide
  ([`cloud-sync.md`](../../topics/disaster-recovery/cloud-sync.md)), and a
  signature is uploaded after its archive, so each target keeps it at least as
  long as the archive. OCI's `max_age` is read from the source object's
  last-modified time, which is later for the `.sig`, so a signature can be
  offered after its archive passed the ceiling and never the other way round.
- `pick_latest` in `restore_all.py` takes any object named
  `<host>-<app>-<timestamp>.` followed by anything, so a `.sig` would be chosen
  as the newest object, and the hourly freshness check counts any object newer
  than its age as a backup. Both have to exclude `.sig` objects.

## Decision

- **One key per host.** Each `backup_agent` host has an Ed25519 signing key,
  generated on that host, readable by root only and never mounted into the agent
  container. It signs for the host's own archives only.
- **A detached signature beside each archive.** A host-side unit signs each
  archive the agent uploaded, and only those, with `ssh-keygen -Y sign -n homelab-backup` and uploads
  `<archive name>.sig` to the same prefix, through the host's own SeaweedFS
  identity. `cloud_sync` relays it with the archive.
- **Sign only what the agent uploaded.** The unit signs an object only if the
  agent's log records its upload to S3 and the bucket holds one version of it.
  An object the log does not show is left unsigned and named, which the
  freshness alert below reports. An object with more than one version is left
  unsigned and fails the unit.
- **Pinned public keys.** An `allowed_signers` file in the repository holds one
  line per host, with the host name as the principal. A new or replaced key is a
  reviewed diff. The restore reads the file from the checkout it runs from, never
  from the place it fetches archives.
- **Verify before use.** A restore verifies the archive's signature against the
  principal for the host in its manifest entry before it decrypts or applies
  anything. Candidates for "newest" are only objects that have a `.sig`; `.sig`
  objects are never themselves candidates. A newer object with no `.sig` is
  skipped, not refused, and the restore names each one it skipped. An unsigned
  object is never applied, and a signature that arrives late costs a restore in
  that window the previous signed archive and nothing else.
- **Alert on a signature that does not come.** The hourly freshness check
  ([ADR 0012](../0012-verifying-backups-actually-land/revision-000.md)) also
  alerts on an archive left without a `.sig` past a threshold kept in the
  repository, so a unit that stopped signing is noticed before a restore skips
  what it should have used.
- **Refuse, don't fall back.** If the newest object fails verification, the
  restore stops, names the object and why, and applies nothing. An operator can
  name an older archive on purpose; the restore never chooses one silently.
- **Signatures follow their archive.** The signing unit deletes the `.sig` of
  an archive that is no longer listed under the host's prefix, with a plain
  delete through the host's own identity, and never while the archive is listed.
  `backup_agent` still prunes archives alone. On a bucket with Object Lock
  ([ADR 0081](../0081-protecting-on-site-backup-archives-from-their-writer/revision-000.md))
  the delete leaves a marker that the lifecycle rules remove once the
  signature's lock has ended; on one without, it frees the space. The order in
  which the lock and the signing land does not matter, because the unit's delete
  is the same in both.
- **Rotation.** A replaced or rebuilt host gets a new key and a new line. The old
  line stays, with `valid-before` set to the replacement time, and the restore
  verifies at the signature time the archive's name carries, so archives signed
  by the retired key still verify.

## Alternatives considered

- **One shared signing key.** Simpler to pin and rotate, and a compromise of any
  one host then forges every host's archives. Per-host keys keep that to the
  compromised host.
- **Sign with the backup GPG key.** Its private half stays offline and is on no
  host by design, so it cannot sign online. A second GPG keyring per host would
  need an agent and expiry handling on every host that `ssh-keygen` does not.
- **A hash manifest committed to the repository.** One commit per backup per
  app, nightly, and a pin that moves faster than a reviewer can look.
- **Rely on object versioning or object lock.** They protect an existing object
  from overwrite or delete, which [ADR 0010](../0010-preventing-homelab-side-deletion-of-offsite-copies/revision-000.md)
  covers, and not a new object inserted beside it.
- **Authenticated encryption with a per-host symmetric key.** It proves the
  writer, and every host would then hold a key that decrypts its backups, which
  the offline private key exists to prevent.

## Consequences

- Every archive gains a second object, and a new unit on each backup host.
- The signing key is a new secret on each host. It is root-only, and a root
  compromise of that host yields signed forgeries for that host's own apps, which
  is the residual risk the threat model already accepts.
- A restore of a host whose key was never pinned refuses until the key is
  pinned. First deploy of a host adds a step: its public key goes into
  `allowed_signers` through a pull request.
- A restore that runs before a signature lands, or after one is removed, takes
  the previous signed archive and names what it skipped. Removing a `.sig` is
  therefore the same rollback as removing the archive, which is out of scope.
- An archive the agent's log no longer holds (the log rotates, or the
  container is replaced) is never signed, and the freshness alert reports it.
  The unit runs every ten minutes, so this takes a backup volume of the log's
  size in that time.
- Archives made before this lands have no signature. The restore needs an
  explicit, logged override for them until the retention window has passed.
- [`backup-threat-model.md`](../../topics/disaster-recovery/backup-threat-model.md),
  [`backup.md`](../../topics/disaster-recovery/backup.md) and
  [`restore.md`](../../topics/disaster-recovery/restore.md) describe the signing
  and the refusal when it lands.

## Invariants

- A restore never decrypts or applies an object whose signature does not verify
  against the pinned key for its host.
- No signing key is in the agent container, in the repository or off its host.
- `allowed_signers` changes only through a reviewed diff, and the restore never
  reads it from the archive store.
- A failed verification stops the restore. It never selects an older archive.
- A signature is removed only after its archive is no longer listed.
- The unit signs an object only if the agent's log records its upload and the
  bucket holds one version of it.

## Non-goals

- Rollback to an older genuine archive by deleting newer ones.
- Confidentiality of archives, which the GPG encryption provides.
- The OpenBao raft snapshot, which is restored by hand from the operator's own
  copy ([`backup-restore.md`](../../topics/security/openbao/backup-restore.md)).

## Validation

- Unit tests for the restore's selection and verification: a valid signature
  passes; an altered archive, a signature by another host's key, an unlisted key,
  another namespace and a missing `.sig` each refuse; a newest object that fails
  does not fall through to the previous one; `.sig` objects are never picked as
  the archive; a newer object with no `.sig` is skipped and named, and the
  previous signed archive is chosen.
- A Molecule scenario puts an object into the bucket that the agent did not
  upload and shows it is never signed and the unit still succeeds, then
  overwrites an archive the agent did upload and shows the unit names it, does
  not sign it and fails.
- A Molecule scenario relays an archive and its `.sig` to a target and shows both
  there, and the agent container cannot read the signing key.
- A Molecule scenario with two fake hosts: each signs, and the controller
  verifies each and refuses the other's archive filed under the wrong prefix.
- A test that fails when an app host has a backup schedule and no line in
  `allowed_signers`.

## Reconsideration triggers

- A host other than `storage` is given a path to write another host's prefix.
- A backup host's key is suspected exposed. Replace it, and treat its archives
  since the exposure as unverified.
- `docker-volume-backup` gains signing of its own.
