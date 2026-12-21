---
id: EXP-offsite-lock-settings-check
title: "How could the lab check that an off-site bucket's lock and lifecycle settings still match what the repository declares?"
type: exploration
status: open
summary: "Whether a check can read each bucket's lock and lifecycle settings, or test the lock by its behaviour, with a credential that cannot change them, and who runs it."
topic: backup-recovery
related: [ADR-0006, ADR-0010, ADR-0101]
---

# The question

The off-site copy's protection against deletion is a lock set in each provider's
console, out of band, so nothing on-prem can change it
([ADR 0010](../decisions/0010-offsite-copy-deletion.md),
[`cloud-sync.md`](../topics/disaster-recovery/cloud-sync.md)). The repository records what the
settings should be, and nothing reads them back. A setting changed by hand, or
lost with a rebuilt bucket, would leave the relay running as if the lock stood. What
could confirm it does, without giving the check the power to change it?

## What bears on it

- **What is declared.** [`cloud-sync.md`](../topics/disaster-recovery/cloud-sync.md) holds a
  table of each cloud's lock window, delete-after and the console setting that carries them,
  and says each lock is strictly shorter than its delete-after.
- **The credential is the constraint.** The relay holds a write credential, and for R2 the
  admin token can change the lock rules
  ([`backup-threat-model.md`](../topics/disaster-recovery/backup-threat-model.md)). A check
  that read the settings with a token that could also change them would put the power
  ADR 0010 withholds back on-prem. Whether each provider offers a token that can read the
  lock and lifecycle configuration and not change it is not known.
- **Reading and testing are different.** Reading a setting says what is configured. A
  behavioural test says what holds: write a canary version, try to delete it by its
  version id with the relay's credential, and expect a refusal. That needs only the
  writer's credential, and it shows nothing about how long the lock is.
- **The same shape exists on-site.** `seaweedfs_bucket/molecule/identity_scoping`
  asserts that a delete of a fresh archive by its version id is refused for the writing
  host and the bucket-admin identity
  ([`backup-threat-model.md`](../topics/disaster-recovery/backup-threat-model.md)). Nothing
  does the same against the three clouds.
- **Not examined.** What each provider's read-only scopes permit, and whether a version's
  retain-until date can be read with the writer's credential.

## Options

- **Read the settings with a read-only credential and compare them with the table.** A
  scheduled job, with a heartbeat while they match. It checks the duration as well as the
  lock. It needs a new credential class per provider, which the rotation machinery would
  have to issue, and only exists where a provider offers a read-only scope.
- **Test the lock by its behaviour.** A canary write and a refused delete, run with the
  relay's own credential. No new credential, and it catches a lock that is gone. It
  does not catch one that was shortened, and each canary stays stored until its lock ends.
- **Add the read to the exercise cadence.** A step of the exercises reads each console setting
  against the table ([ADR 0101](../decisions/0101-dr-exercise-cadence.md)). No credential and no
  job, and a lock can be wrong until the next exercise.
- **Declare the settings in code.** It would show drift by itself, but ADR 0010 keeps the
  settings out of the repository's management, since whatever applies them needs the
  access that the design withholds from anything on-prem.

## Leaning

The behavioural test and the exercise step together: the first catches a lock that is
gone between exercises, the second reads the duration, once per exercise. A read-only credential is worth
adding only if a provider offers one that cannot change a rule. What would change this:
a provider's read scope turns out to be separable, which makes the first option the
single check.
