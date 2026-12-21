---
id: EXP-second-cloud-archive-window
title: "Can a second cloud hold the game-world archive for a short window of its own?"
type: exploration
status: open
summary: "How a second cloud can hold the game-world archive for a window that differs from the other apps' archives, without changing the retention of anything already stored there."
topic: backup-recovery
related: [ADR-0006, ADR-0010, ADR-0068]
---

# Can a second cloud hold the game-world archive for a short window of its own?

The game-world archive is held by one cloud besides SeaweedFS, and its window there is shorter than the other apps' because
of that provider's free-tier limits. A copy at a second provider would survive the loss of either of the other two, but the
archive needs a much shorter window than the other apps' archives, and what holds those is a retention that applies to the
whole bucket. A second cloud can take the archive only if its window can differ without weakening anything else stored there.

## What bears on it

- **Where each app goes.** Every backed-up app except the game world is relayed to R2 and B2; the game world alone is relayed
  to OCI ([`cloud-sync.md`](../topics/disaster-recovery/cloud-sync.md#targets)).
- **One lock per bucket.** R2 and B2 each apply one lock and one delete-after to every object in a bucket, so an archive sent
  there stays about a month, many times the window that suits it and past a free allowance. A rule for one prefix does not fit
  the existing buckets: on R2 the longest retention wins where rules overlap, and on B2 the default bucket retention applies to
  every prefix. A different window needs a separate bucket, or on B2 a retention set per object.
- **A target is a name with its own bucket and credentials.** `cloud_sync_targets` maps a name to a bucket, an endpoint and
  write credentials, a job is one app and target pair, and an app lists its targets in `backup.cloud_targets`
  ([ADR 0068](../decisions/0068-backup-defaults.md)). A second bucket on a provider is a second target name.
- **Settings are made by hand** in the provider's console, out of band
  ([ADR 0010](../decisions/0010-offsite-copy-deletion.md)), and a relay's credentials keep one blast radius per provider
  ([ADR 0006](../decisions/0006-offsite-backup-credentials.md)).
- **The transfer cap bounds what a bucket holds** at the cap times the days its objects are kept
  ([`cloud-sync.md`](../topics/disaster-recovery/cloud-sync.md#transfer-cap)), so a short window and a cap that carries a missed
  day pull against the free allowance.
- **Constraints any answer keeps:** the relay stays additive (`rclone copy --immutable`, never `sync`); an archive reaches a
  cloud before SeaweedFS prunes it; a new bucket or rule never shortens the lock or delete-after of an archive already stored;
  a lock on a new bucket stays strictly below that bucket's delete-after.
- **Not examined.** The free allowances as they stand now, the request counts the relay would make at each provider, and whether
  restore discovery finds an archive that only some of an app's targets hold.

## Options

1. **A dedicated bucket per provider** with its own lock and lifecycle rules for the short window and one new target name each.
   It needs the bucket made by hand in each console, a write and a read credential scoped to it, entries in
   `cloud_sync_targets` and the restore-discovery credentials, and updates to the topic docs.
2. **Retention set per object on B2.** The shared bucket keeps its default and the archive carries a shorter retention at upload.
   R2 cannot do this and still needs option 1, and it needs a credential allowed to write retention.
3. **One cloud, as today.** SeaweedFS and one cloud hold two copies.

Either of the first two leaves a second question, which archives each provider receives. One answer splits the window by age:
the newest archives go to R2 and B2 as they land and expire there after a few days, and the third cloud receives an archive only
once it is older than that band, selected by `--max-age` on the first jobs and `--min-age` on the other.

## Leaning

None. Whether a second cloud copy is wanted at all, given two copies already exist, is the first thing to settle.
