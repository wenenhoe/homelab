---
id: EXP-backup-object-past-retention
title: "How should the backup bucket report a current object that has outlived its app's retention?"
type: exploration
status: open
summary: "Nothing in the bucket removes or flags a current archive once its agent stops pruning; whether to alert on it from the lifecycle check, expire it by rule, or both."
topic: backup-recovery
---

# How should the backup bucket report a current object that has outlived its app's retention?

Each backup agent prunes its own archives by its app's retention, and the bucket's lifecycle rule
only clears what a prune leaves behind. An archive that is still the current version of its key,
long after its app's retention, is neither removed nor reported. The question is whether to
report it, expire it, or both, and where the limit comes from.

## What bears on it

- **What the rule removes.** The `expire-superseded` rule expires noncurrent versions after one
  day, removes a delete marker once no version is left behind it, and aborts stale multipart
  uploads. It has no expiration for a current version, so a current archive leaves the bucket
  only when its agent deletes it.
- **What the check reports.** `seaweedfs-lifecycle-check` fails on a version noncurrent for more
  than 48 hours and on a delete marker left alone for more than 96 hours. It does not look at a
  current version's age.
- **Why an agent may stop pruning.** A host that is off, an agent whose prune step fails, or an
  app removed from the host's plan leaves its last archives current. Each case also stops new
  archives, which the freshness heartbeat reports for the live apps; a removed app has no
  heartbeat and no one watching its prefix.
- **The lock does not decide this.** The compliance lock holds an object for
  `backup_defaults.retention_days` from its upload. It makes an early delete fail and says
  nothing about a late one.
- **Retention differs by app.** The limit is each app's own prune window from the backup plan, not
  the lock window, so the check's config would carry a limit per prefix and the role would have to
  derive it from the plan.
- **Off-site copies.** `cloud_sync` copies with `--immutable` and applies its own age limit per
  provider, so what is current on-site does not decide what is kept off-site.

## Options

- **Report only.** `check.py` lists the current versions per prefix and fails when one is older
  than the prefix's retention plus a margin. It deletes nothing and needs one number per prefix
  in the rendered config. Cost: a removed app's archives stay until a person acts, and the
  signal is an alert, not a cleanup.
- **Expire by rule.** An `Expiration` of N days on the bucket makes the worker delete a current
  version, which writes a marker the existing rule then clears. One number applies to the whole
  bucket, so it must be at least the longest retention of any app, and it removes an archive that
  is the last good copy of a host whose agent has stopped. Cost: a rule that can delete the only
  restorable archive, and a bucket-wide limit that is looser than most apps' own.
- **Both.** Report at each app's limit and expire at a bucket-wide limit well above the longest
  one, so the report always fires first. Cost: two numbers to keep in step.

## Leaning

Report first. A deletion that removes the last archive of a stopped host needs a reason beyond
tidiness, and the report shows how often the case arises. If it is never seen, the rule is not
needed. The per-prefix limit should come from the backup plan so a new app needs no setting of its
own.
