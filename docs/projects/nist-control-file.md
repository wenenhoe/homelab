---
id: PROJ-nist-control-file
title: NIST Control File
type: project
status: not-started
plan: draft
blocked: false
summary: One validated control file that lists the NIST controls the repository shows evidence for, replaces the NIST page's Reviewed at table, and is rendered into the page.
decision: ADR-0128
standalone: "Documentation tooling for one page; it serves no initiative and shares no decision lineage with a project."
---

# NIST Control File

Carries out [ADR 0128 (NIST-guided posture)](../decisions/0128-nist-guided-posture.md): a machine-readable file of the controls the repository shows evidence for, checked on every change and rendered into the NIST page, in place of a hand-kept table of revisions. It is staged because the file and its check must exist before anything is rendered from it, and the scope by family waits on a choice the decision leaves open.

## Scope

In: the control file and the check that validates it; the file's seed, taken from the mappings the NIST page makes today whose evidence is `accepted`; the removal of the page's `Reviewed at` table and of the check that read it; the page's per-control sections generated from the file; the family scope recorded in the file and checked against it.

Not in: the private gap analysis, which lives outside this repository and is never cited here; a priority or rank on any control or project ([ADR 0082 (Choosing the next project)](../decisions/0082-choosing-the-next-project.md)); a control tag on any decision; a coverage score; the revision of [ADR 0028 (Doc metadata)](../decisions/0028-doc-metadata.md), which is its own change.

## Decision

Implements [ADR 0128 (NIST-guided posture)](../decisions/0128-nist-guided-posture.md), `working` with one open assumption (that publishing the family scope with the file shows no gap), so this project is a draft plan and its stages are read again against the approved decision. Stage 3 does not start before that assumption is settled in the decision.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The control file, its check and its seed | Not started | A check fails a status outside `in place`, `not applicable` and `out of scope`, evidence that does not resolve, evidence whose decision is not `accepted`, and evidence at a later revision than the one pinned; each case has a test; the seed holds the controls the page maps today with `accepted` evidence; the page's `Reviewed at` table and its check are removed in the same change |
| 2 | The page generated from the file | Not started | The NIST page's per-control sections are rendered from the file by the doc site, each with its status, what the match covers and its evidence links; the hand-written sections are gone; the rendered page shows no status but the three |
| 3 | The family scope | Not started | The file names each family as in scope or out of scope with a reason that names a design choice, and the check fails a control whose family is not named; the page renders the scope |

### Stage 1

The file is one YAML file beside the page, so a reader of the page finds it, and a doc check in the drift family reads it, as `check_nist_alignment_currency` read the table. Evidence is a decision lineage with the revision it was reviewed at, a topic doc or a check. A control that cites a decision enters the file only once that decision is `accepted`: an `approved` or `working` record is a plan, not evidence. A control with no evidence is absent, never a row with a status that says it is unmet.

## Acceptance criteria

- [ ] The control file is validated by a check that runs in `pre-commit`, with tests for each failing case in Stage 1.
- [ ] The NIST page has no `Reviewed at` table and no hand-written per-control section; both come from the file.
- [ ] No file in the repository records a control as unmet, partial or planned, and the check refuses a status that would.
- [ ] The file carries no priority and no rank, and no decision carries a control tag.
- [ ] The family scope is in the file and the check holds the controls to it.
- [ ] [`doc-checks.md`](../topics/documentation/doc-checks.md) describes the check in place of the NIST row it replaces.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply
without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter once it is set at the start of building, enforced; it will name the control file, the NIST page, the check and its tests, the doc site's generator for the page, and `doc-checks.md`.
- **Must not change:** any decision revision other than by the closing checklist; the private repository; any text that states what is unmet.
- **Relevant files and interfaces:** [`nist-800-53-alignment.md`](../topics/security/policy/nist-800-53-alignment.md), `check_nist_alignment_currency` in `tools/doc_scripts/check_doc_drift.py`, and the doc site's page builders under `tools/doc_site/`.
- **Required checks:** `pre-commit run --all-files`, and the unit tests of the new check.

## Open items

- The families in scope are the maintainer's choice, made in [ADR 0128 (NIST-guided posture)](../decisions/0128-nist-guided-posture.md) before Stage 3.
- Whether a control's "what the match covers" sentence lives in the file or stays in the page's text is decided in Stage 2.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
