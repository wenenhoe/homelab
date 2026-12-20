# NIST SP 800-53 Alignment (Selective, Not a Compliance Program)

This repo has no compliance driver, no assessor, and no ATO — nothing
here is an attestation. While designing this repo's doc governance and
access model, a handful of practices already adopted for their own
reasons turned out to closely resemble a specific NIST SP 800-53
control's intent. This page names those, honestly, in one place — it
doesn't score coverage, chase a full control baseline, or tag
individual docs with a label that then has to be kept in sync forever
(see
[ADR 0028 (Doc metadata)](../../../decisions/0028-doc-metadata.md)
for why per-doc tagging was tried and rejected). How the page is meant to
guide the posture, and not only record resemblance, is the question of
[ADR 0128 (NIST-guided posture)](../../../decisions/0128-nist-guided-posture.md),
which is still `working`; until it is accepted this page is what exists.

Each control below was checked against actual repo content, not assumed
from the control's title, and each section says what the match covers. A
control with no decision behind it stays unmapped and says so, rather
than being quietly dropped.

## RA-3 — Risk Assessment

Every `working` decision revision that depends on something unverified
carries an `## Assumptions` section: the claim, why the decision
breaks if it's wrong, and how/when it gets checked. That's RA-3's core
intent — identify and evaluate risk before committing — running as a
documentation habit instead of a formal risk register. A revision
can't be `approved` while any entry remains; a resolved one folds into
Context and is deleted (see
[`docs/decisions/README.md#assumptions`](../../../decisions/README.md#assumptions)).

## RA-5 — Vulnerability Monitoring and Scanning

[ADR 0071 (Image vulnerability assessment)](../../../decisions/0071-image-vulnerability-assessment.md)
decides a weekly scan of every deployed container image, ranked by how
reachable each image is and what its compromise would grant. That is
RA-5's intent — monitor for vulnerabilities on a defined schedule,
analyze what the scans find, and remediate by risk — in the places this
repo can act. The scan is checked against the repo's own image inventory,
so a gap in coverage is visible; each run records how fresh the
vulnerability database it used was; and each fixable finding is tracked
from its first sighting, so the time to remediate is measurable against
a target set per priority band. See
[`security-scanning.md`](security-scanning.md#image-vulnerability-assessment).

What it isn't: it covers container images only, not host operating
systems; the remediation targets are measured, not enforced; and a fixed
package version doesn't mean a published image carries the fix.

## CM-2 — Baseline Configuration

[ADR 0001 (Host config from repo)](../../../decisions/0001-host-config-from-repo.md) is
this, directly: every host's configuration is defined by Ansible roles
and applied idempotently, replacing manual per-host `docker compose`
over SSH. The roles themselves ([`ansible/roles/`](../../../../ansible/roles))
are the baseline.

## CA-7 — Continuous Monitoring

[ADR 0012 (Backup verification)](../../../decisions/0012-backup-verification.md) (per-host
backup freshness checks) and
[ADR 0026 (High-value secret read alerts)](../../../decisions/0026-high-value-secret-read-alerts.md)
(a per-read watcher pushing a heartbeat to Gatus) are both, concretely,
ongoing monitoring of a specific failure mode rather than a
point-in-time check. The
[`off-site-monitoring`](../../../projects/off-site-monitoring.md) project — and
its
[working decision](../../../decisions/0049-site-loss-monitoring.md) —
extends this further, removing Beszel and Gatus's own single point of
failure. [ADR 0072 (Job heartbeats)](../../../decisions/0072-job-heartbeats.md)
adds one monitored endpoint per scheduled job, generated from the same
definitions that install the job's push, so a job that stops running raises
an alert and a job and its monitor cannot drift apart.

## CP-9 — System Backup

[ADR 0010 (Offsite copy deletion)](../../../decisions/0010-offsite-copy-deletion.md) (`cloud_sync`
relays encrypted backups offsite) and
[ADR 0111 (Secrets store recovery)](../../../decisions/0111-secrets-store-recovery.md)
(OpenBao's own raft-snapshot push, kept standalone from the app-backup
path) are the two mechanisms that exist specifically to answer "is
there a copy of this data somewhere else."

## AC-2 / IA-2 — Account Management / Identification & Authentication

[ADR 0020 (Automation identity scope)](../../../decisions/0020-automation-identity-scope.md)
and
[ADR 0025 (Admin without root token)](../../../decisions/0025-admin-without-root-token.md)
are the two ADRs that actually decide how an automation identity gets
created and scoped in OpenBao (an AppRole, not a shared token). Two
records, `approved` and not yet `accepted`, extend the same question to
identities that don't exist yet: the pending copy of
[ADR 0020 (Automation identity scope)](../../../decisions/0020-automation-identity-scope.next.md)
replaces the one broad AppRole with four, each bound to a source network,
and
[ADR 0047 (First-credential bootstrap)](../../../decisions/0047-first-credential-bootstrap.md)
decides how the first credential reaches an identity (controller's own
authentication, not just what it authenticates to).

## CM-8 — System Component Inventory

[ADR 0121 (Component inventory)](../../../decisions/0121-component-inventory.md)
makes the repo's own declarations the inventory: hosts in
[`inventory.yaml`](../../../../ansible/inventory/inventory.yaml), the apps each
host runs in its `host_vars`, and what does not vary by host once in
[`app_catalog.yaml`](../../../../ansible/inventory/group_vars/all/app_catalog.yaml).
That is CM-8's intent for those two kinds of component: one list that is also
what gets deployed, and a check on every pull request that no listed app is
missing its entry. The record was written after the structure was in use.

What it isn't: it records what is declared, not what is observed on a host; it
leaves out host packages, the units and containers a role installs, and anything
the two lists don't name; and its only review is the check on each change.

## CM-3 / CM-5 — Configuration Change Control / Access Restrictions for Change

[ADR 0076 (Branch separation)](../../../decisions/0076-branch-separation.md) decides that `main` is
production and accepts only pull requests that pass the required checks, that
the dependency-update app can push to its own branch and cannot merge into
`main`, and that a promotion is merged by the maintainer.
[ADR 0112 (Landing a patch series)](../../../decisions/0112-landing-a-patch-series.md) decides how a
series of changes reaches `main`: replayed with the checks first, then one
pull request per layer, each confirmed by the maintainer before it merges, and
stopped for the maintainer when a layer touches a hook, CI or tooling path.
[ADR 0122 (Where coding-agent work runs)](../../../decisions/0122-where-coding-agent-work-runs.md)
supports both: a coding agent edits and delivers files and holds no credential
for the repository.

What the match covers: who may change what reaches production, and what must
pass first. It is a single-maintainer arrangement, and no decision here claims
a formal security impact analysis.

## SR-4 / SI-7 — Provenance / Software and Information Integrity

[ADR 0107 (Pinned artifact provenance)](../../../decisions/0107-pinned-artifact-provenance.md) gives
every pinned release and image a tier, and a check verifies each against the
publisher's own signature or attestation with a key or identity committed in
the repository, never fetched. [ADR 0108 (Images a deploy runs)](../../../decisions/0108-images-a-deploy-runs.md)
pins every deployed image reference by digest, so the digest decides what
runs, and
[ADR 0096 (Pre-commit hook pins)](../../../decisions/0096-pre-commit-hook-pins.md) does the same for
the hooks that check a change.

What the match covers: a pin is checked against what the publisher states
where the publisher states anything, and the registry records the tier of each
artifact, including that a publisher offers nothing to verify.

## IA-5 — Authenticator Management

[ADR 0023 (Cloud credential logic reuse)](../../../decisions/0023-cloud-credential-logic-reuse.md)
puts cloud credential rotation on a schedule (leaf credentials every 30 days,
rotation credentials every 90). [ADR 0109 (Cloud credential expiry)](../../../decisions/0109-cloud-credential-expiry.md)
gives every cloud credential a 90-day window, enforced by the provider where
it can be and by a timer-run check otherwise, with an alert as the deadline
nears. [ADR 0110 (R2 admin token custody)](../../../decisions/0110-r2-admin-token-custody.md) decides
where the one credential a person has to renew is kept, and alerts on every read
of it.

What the match covers: the lifetime and rotation of cloud provider credentials.
It does not decide passwords, certificates or the operator's own credentials.

## CP-4 — Contingency Plan Testing

[ADR 0101 (DR exercise cadence)](../../../decisions/0101-dr-exercise-cadence.md) decides that each
system has a recovery tier, derived from the app catalog, and that the tier sets
how often it is exercised: restores, host rebuilds, a key-custody check, tabletops
and a staged total-loss exercise. The framework and the cadence are public; what
an exercise found is kept privately, so this page cites no result.

## CP-10 — System Recovery and Reconstitution

[ADR 0099 (Rebuilding security from nothing)](../../../decisions/0099-rebuilding-security-from-nothing.md)
decides how the security host is rebuilt when OpenBao and the certificate
authority are lost with it: staged, with the operator's steps kept manual.
[ADR 0111 (Secrets store recovery)](../../../decisions/0111-secrets-store-recovery.md) is the copy it
restores from.

What the match covers: the security host. Other hosts are rebuilt from the
repository ([ADR 0001 (Host config from repo)](../../../decisions/0001-host-config-from-repo.md)) and
their backups.

## What this page is not

Not maintained as compliance evidence, and not linked from the ADRs
and projects it references — they stay untouched, deliberately (see
ADR 0028 linked above for why). `check_doc_drift.py` catches
one specific staleness case mechanically: a linked ADR going
a linked ADR at a later revision than its row under [Reviewed at](#reviewed-at) fails the build until this page is reviewed (see
[`docs/topics/documentation/doc-checks.md#docs-drift-check`](../../documentation/doc-checks.md#docs-drift-check)). It does
*not* catch a still-`accepted` ADR's reasoning changing enough to
break a mapping, or a new ADR that should be added here — both stay on
whoever's making that change, the same way most of this repo's
cross-doc currency does.

## Reviewed at

The revision of each linked ADR the mapping above was checked against. `check_doc_drift.py` fails when a linked ADR is at a later revision than its row, or has none, so the mapping is reviewed in the change that revises the decision.

| ADR | Revision |
| :--- | ---: |
| 0001 | 0 |
| 0010 | 0 |
| 0012 | 0 |
| 0020 | 1 |
| 0023 | 0 |
| 0025 | 0 |
| 0026 | 1 |
| 0028 | 0 |
| 0047 | 0 |
| 0049 | 0 |
| 0071 | 0 |
| 0072 | 0 |
| 0076 | 0 |
| 0096 | 0 |
| 0099 | 0 |
| 0101 | 0 |
| 0107 | 1 |
| 0108 | 0 |
| 0109 | 0 |
| 0110 | 0 |
| 0111 | 0 |
| 0112 | 4 |
| 0121 | 0 |
| 0122 | 2 |
| 0128 | 0 |
