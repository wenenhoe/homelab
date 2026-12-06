---
id: PROJ-keep-records-whole
title: "Keep decision records whole"
type: project
status: building
blocked: false
summary: "Add the sibling step to the checklist before a lineage, and remove the merge rewriter, the similar-problem and cluster signals with their table, and demote with its ledger, then accept the decision."
decision: ADR-0037/6
allowed_paths:
  - docs/decisions/README.md
  - docs/decisions/TEMPLATE.md
  - docs/decisions/remov*.md
  - docs/README.md
  - docs/topics/documentation/doc-checks.md
  - docs/topics/documentation/doc-site.md
  - docs/topics/documentation/project-checks.md
  - docs/topics/engineering/ci/pipeline.md
  - .config/.pre-commit-config.yaml
  - tools/doc_scripts/merge_adr_*.py
  - tools/doc_scripts/suggest_adr_consolidation.py
  - tools/doc_scripts/check_accepted_records.py
  - tools/doc_scripts/check_doc_drift.py
  - tools/doc_scripts/check_retired_numbers.py
  - tools/doc_scripts/doc_remov*.py
  - tools/doc_scripts/doc_retired.py
  - tools/doc_scripts/generate_doc_indexes.py
  - tools/tests/doc_scripts/test_merge_adr_*.py
  - tools/tests/doc_scripts/test_suggest_adr_consolidation.py
  - tools/tests/doc_scripts/test_check_accepted_records.py
  - tools/tests/doc_scripts/test_check_doc_drift.py
  - tools/tests/doc_scripts/test_check_retired_numbers.py
  - tools/tests/doc_scripts/test_doc_remov*.py
  - tools/tests/doc_scripts/test_doc_reliance.py
  - tools/tests/doc_scripts/test_generate_doc_indexes.py
  - tools/tests/doc_site/test_decision_index.py
sweep_terms:
  - merge_adr_links
  - doc_removed
  - ledger_errors
  - removal_errors
  - kept_separate
  - similar_problems
  - tight_clusters
  - docs/decisions/removed
---

# Keep decision records whole

Carries out [ADR 0037 revision 6 (Decision and project workflow)](../decisions/0037-decision-and-project-documentation-workflow/revision-006.md): a new case of an existing question is a revision of its lineage, and accepted records are no longer merged or demoted. It is staged because each retired operation has its own code, tests and docs, and each stage leaves the checks passing. Each stage is one pull request.

## Scope

- The checklist before creating a lineage gains the sibling step, and the README says a revision may add a case as well as replace a solution. Lettered candidates get no new use in its text.
- The merge rewriter and its test go, with the Merge bullet of the README.
- The report loses the similar-problem and tight-cluster signals and the reading of the table of records kept apart, and the README loses that table. It keeps the implementation-detail signal and the active-projects part.
- Demote goes, with the ledger code and file, the ledger rows of the drift check and the generated index, and the removal rule of `check_accepted_records.py`, which becomes a check that an accepted lineage stays in the tree.

Not in:

- The code that reads lettered candidates (`doc_graph.py`, `doc_frontmatter.py`, the index): ADR 0044 still has one, so it goes when that lineage's generation is decided.
- The retired-number scan and its hook, `former_ids` and the generated index entries for the numbers already retired, the frozen-section guard, condense and the cut of a superseded revision, and `renumber_adr_patches.py`: the revision keeps them.
- Reasoning in accepted revisions that names a retired operation. It is frozen.

## Decision

[ADR 0037 revision 6](../decisions/0037-decision-and-project-documentation-workflow/revision-006.md).

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Stop merging: the sibling step in the README, the merge rewriter and its test removed | Done | The checklist has the step and the README no Merge bullet; no file names `merge_adr_links`; the doc checks and the unit tests pass |
| 2 | Retire the similar-problem and cluster signals and the table of records kept apart | Not started | The report lists implementation detail and active projects only; the README has no table; no file names `kept_separate`, `similar_problems` or `tight_clusters` |
| 3 | Retire demote and the removed-numbers ledger | Not started | No ledger file, ledger code or ledger row; a removed accepted lineage fails the PR check; the retired-number scan reads `former_ids` alone; the generated index still shows the 17 retired numbers |

## Acceptance criteria

- [ ] The decisions README states the sibling step and no operation that merges or demotes.
- [ ] No tracked file outside accepted revisions names a removed script, function or file listed in `sweep_terms`.
- [ ] `pre-commit run --all-files` passes, including `check-retired-numbers` over the 17 numbers already retired.
- [ ] ADR 0037 revision 6 is `accepted`, and revision 5 is `superseded` and cut to its frozen sections.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply
without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** the frozen sections of any accepted revision; the retired-number scan's behaviour for a number in `former_ids`; the cut of a superseded revision.
- **Relevant files and interfaces:** [`docs/decisions/README.md`](../decisions/README.md), the `tools/doc_scripts/` files above, and [`doc-checks.md`](../topics/documentation/doc-checks.md) for what each check says.
- **Required checks:** `pre-commit run --all-files`, the unit tests under `tools/tests/doc_scripts/` and `tools/tests/doc_site/`. Every stage changes `tools/` or `.config/`, so each is on [the stop list](../topics/engineering/writing-a-series.md#the-stop-list) and its patches are read before delivery.

## Risks

- The generated index and the retired-number scan read the ledger file today; stage 3 changes both in one pull request so neither reads a file that is gone.

## Open items

None.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
