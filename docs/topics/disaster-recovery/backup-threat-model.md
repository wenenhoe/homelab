# Backup Threat Model

The backup design assumes one adversary: a compromised app host (`services`, `security`, or `play`). A compromised `storage` host and a network-level attacker are out of scope. The asset is the offsite copy, which exists to survive the loss of the host it protects — so a credential that host holds is exactly as dangerous as the access it grants. Every app host's `backup_agent` holds a live, write-capable S3 credential by necessity, which makes that credential's reach the thing to bound.

The reasoning and the alternatives considered are in [ADR 0006 (Offsite backup credentials)](../../decisions/0006-offsite-backup-credential-blast-radius/revision-000.md) (credential scope) and [ADR 0010 (Offsite copy deletion)](../../decisions/0010-preventing-homelab-side-deletion-of-offsite-copies/revision-000.md) (deletion propagation). This page states what holds today. The mechanism itself is in [`backup.md`](backup.md) and [`cloud-sync.md`](cloud-sync.md).

## Constraints

| Compromised host | Backup credentials it exposes | What it can damage |
| :--- | :--- | :--- |
| `services`, `play` | Its own SeaweedFS identity, scoped to its own prefix; no cloud credential | Its own SeaweedFS archives |
| `security` | Its own SeaweedFS identity, and through OpenBao every cloud write credential and the three rotation credentials | [See below](#accepted-residual-risk) |

- Cloud write access is used only on `storage` (`cloud_sync`), so no app host's
  backup path holds a cloud credential. `security` is the exception only because
  it runs the secrets store.
- The SeaweedFS identities are defined in
  `docker/seaweedfs/configs/s3-identity.json.j2` and listed under
  [Storage host](backup.md#storage-host).

## Accepted residual risk

A compromised `security` host reaches the secrets store, and through it the cloud write credentials and the rotation credentials. The offsite copy of every host then rests on the provider-side lock alone, and for R2 the admin token can change the lock rules. Whether the secrets store should leave an app host is not decided.

A compromised app host can still tamper with its own SeaweedFS archives: whatever produces a backup needs some write path to stage it, and that path is equally available to whatever is compromised on the host.

On a bucket with Object Lock ([`backup.md`](backup.md#bucket-creation)) it cannot delete or shorten an archive version it wrote before the window has passed, since its identity holds no action that sets or bypasses retention and compliance binds the bucket-admin identity too. It can still write new objects, which fill the volume, and the lock is an S3-layer control: the filer API and `weed shell` bypass it, and a compromised `storage` host remains out of scope.

## Archive authenticity

An attacker with a write path to a place archives are kept (a SeaweedFS or cloud credential, the relay on `storage`, a provider account) can add an object named with a newer timestamp than the genuine ones, encrypted to the public key. A restore decrypts the newest object, so without a check that object would be restored. Each backup host therefore signs its archives with a key only root on that host can read ([`backup.md`](backup.md#archive-signing)), and a restore verifies the signature against the key pinned for the archive's host, in a file read from the repository checkout, before it decrypts or applies anything ([`restore.md`](restore.md#signature-check)).

- The host signs only an object its agent's log shows it uploaded and that has a single version, so an object planted in the bucket, or a genuine name overwritten, is never signed ([`backup.md`](backup.md#archive-signing)).
- An object with no signature, or one signed by another host's key, a key that is not pinned or for another namespace, is not restored. An unsigned newer object is skipped and named. A newest signed object that fails the check stops the restore and no older archive is chosen in its place, so the failure is seen rather than hidden by a fallback.
- It does not cover rollback: deleting newer genuine archives leaves an older genuine one, signed and valid. It does not cover root on the host that signs, which can sign anything its agent could write, the residual risk above. Protecting archives on `storage` from deletion by their writer is [ADR 0081 (On-site archive deletion)](../../decisions/0081-protecting-on-site-backup-archives-from-their-writer/revision-000.md)'s.
- The pinned keys are the trust anchor. A new or replaced key is a reviewed diff to `allowed_signers`, and the restore never reads that file from the archive store.

## Why the cloud copy holds

`cloud_sync` relays with rclone `copy --immutable`, never `sync`, so nothing on-prem, even fully compromised, can delete or overwrite what has already landed in the cloud: a changed source object fails the relay job instead of replacing the cloud copy. A compromised app host tampering with an archive that has already landed can't change the cloud copy for the same reason. A new archive it makes is relayed like any other, and nothing in the relay judges its contents. Its size is bounded: each job has a cap on what one run copies ([`cloud-sync.md`](cloud-sync.md#transfer-cap)). Setup, per-provider retention and the sync mechanism are in [`cloud-sync.md`](cloud-sync.md).

## Automated coverage

`ansible/roles/seaweedfs_bucket/molecule/identity_scoping` renders the real `s3-identity.json.j2` against a live throwaway SeaweedFS target with two fake backup hosts, and asserts that cross-prefix write and read are denied, that Admin actions aren't available to a scoped identity, and that the `cloud-sync-reader` identity can read and list the whole bucket but cannot write a new object, overwrite one or delete one. The bucket is made by the role, and a delete of a fresh archive by its version id is refused for the writing host and for the bucket-admin identity, with the version still stored afterwards.

`seaweedfs_bucket/molecule/lifecycle_jobs` runs the lifecycle job on demand against the real stack: with a count-based rule standing in for the day count, it removes unlocked superseded versions and a pruned archive's `.sig`, removes a delete marker with nothing behind it, and leaves every version still under a lock. `signals` shows each check withholding its heartbeat on its own condition and sending it again once the condition is gone ([`backup.md`](backup.md#lifecycle-checks)).

`restore_discovery/molecule/discovery_and_restore` signs archives with the keys of two fake hosts, pinned as the restore reads them, and shows a newer unsigned archive skipped and named, the previous signed one chosen, and an archive one host signed and filed under the other's prefix refused with the genuine older archive left unused. `ansible/tests/test_restore_all.py` does the same with real keys for an altered archive, another host's key, an unpinned key, another namespace and a missing key file.

The write-denial assertion matches the `AccessDenied` substring, confirmed against a real SeaweedFS error (`An error occurred (AccessDenied) when calling the PutObject operation: Access Denied.`). The read-denial and Admin-action assertions use the same substring match but haven't been checked against real output; if one proves fragile, that is the assertion to revisit.
