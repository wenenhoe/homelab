---
id: EXP-archive-check-before-relay
title: "Could an archive be checked before it is relayed off site, beyond the signature the host gives it?"
type: exploration
status: open
summary: "Whether a check between an app host's archive and its off-site copy can notice a new archive that does not look like the ones before it, given that the host's own key signs whatever the host wrote."
topic: backup-recovery
related: [ADR-0010, ADR-0012, ADR-0079]
---

# The question

Each host signs the archives it uploads, and a restore verifies the signature against a
key pinned in the repository
([ADR 0079](../decisions/0079-backup-archive-authenticity.md)). The relay copies with
`--immutable`, so what has landed off site cannot change. A new archive the same host
makes is relayed like any other, and nothing in the relay judges its contents
([`backup-threat-model.md`](../topics/disaster-recovery/backup-threat-model.md#why-the-cloud-copy-holds)).
Could a check notice a new archive that does not look like the ones before it, before it is
the newest copy anything restores?

## What bears on it

- **What the signature proves.** It proves the object came from the host's agent, once, with
  a single version. It does not prove the contents are genuine, since root on the host can
  sign anything its agent could write, which the threat model names as accepted
  ([`backup-threat-model.md`](../topics/disaster-recovery/backup-threat-model.md#archive-authenticity)).
- **What bounds the damage.** A restore of the newest archive fails closed on a bad
  signature, the lock keeps older genuine versions for the retention window, and each relay
  job has a cap on what one run copies
  ([`cloud-sync.md`](../topics/disaster-recovery/cloud-sync.md#transfer-cap)). A new archive
  that is signed and wrong is therefore the case left, and it replaces the newest, not the
  older ones.
- **What a check could read without the host's key.** The size against the previous
  archives, the number and names of files inside, and whether an archive opens. It could
  not read the secrets inside, which are encrypted to the public key.
- **What exists.** The freshness check confirms an archive reached the store
  ([ADR 0012](../decisions/0012-backup-verification.md)); it does not read what is in it.
- **Not examined.** How much an app's archive size varies day to day, which decides
  whether a size rule would alert on honest growth, and where a check would run so that a
  compromised host cannot also silence it.

## Options

- **A size and shape rule at relay time.** The relay compares a new archive with the
  recent ones and withholds the heartbeat on a large departure. It is cheap and
  needs no key. It alerts on a legitimate change such as a game world growing, and a
  careful change inside the normal range passes.
- **A scheduled test restore of the newest archive on a clean host.** It proves the archive
  opens and the app starts from it. It needs a clean host and time per app, and it still
  cannot say the contents are the right ones.
- **Delay the relay by a window.** A new archive sits on `storage` for a while before it
  is copied, so a person has time to look. Nothing is judged in the window, and the cloud
  copy of an archive is the one that is locked, so a delay only postpones the lock.
- **Accept the case.** A compromised host is out of scope for the contents of its own
  archives, as the threat model states, and the older genuine archives stay available.

## Leaning

The size and shape rule, because it costs little and reports through a heartbeat
the repository already has, with the test restore for the apps whose loss matters
most. What would change this: a week of real archive sizes shows the rule would alert
more often than a person can read.
