---
id: PROJ-adr-single-file-records
title: "Decision Records as Single Files"
type: project
status: building
plan: confirmed
blocked: false
summary: Moves every decision lineage to one flat file with a revision log, takes the records that are not decisions out of the set, and ends the directory form.
decision: ADR-0037/9
standalone: "documentation tooling that no other project depends on and that names no decision another project builds on"
sweep_terms:
  - superseded_by
  - REVISION_PATH_RE
allowed_paths:
  - docs/decisions/**
  - docs/explorations/**
  - docs/topics/**
  - docs/README.md
  - AGENTS.md
  - tools/doc_scripts/**
  - tools/doc_site/**
  - tools/progress_log/history.py
  - tools/tests/doc_scripts/**
  - tools/tests/doc_site/**
  - tools/tests/progress_log/**
  - tools/ci/**
  - tools/cloud_credentials/**
  - tools/cloud_session/fetch_guard.py
  - tools/openbao_utils/**
  - tools/utils/repo.py
  - tools/vm_lifecycle/**
  - ansible/inventory/group_vars/all/secret_catalog.yaml
  - ansible/module_utils/openbao_kv.py
  - ansible/roles/openbao_cli/tasks/main.yaml
  - ansible/roles/secrets/tasks/*.yaml
  - .config/.pre-commit-config.yaml
  - .config/.markdownlint.yaml
  - .github/renovate.json5
  - .github/workflows/pages.yml
  - .github/workflows/pr-checks.yml
  - .github/workflows/progress-log.yml
  - .github/workflows/renovate-automerge.yml
  - README.md
  - SECURITY.md
  - pyproject.toml
  - docs/architecture/**
  - docker/openbao/watcher/rotation_read_watcher.py
  - tools/tofu_state/state-copy-push.sh
---

# Decision Records as Single Files

Carries out [ADR 0037 revision 9 (Decision and project workflow)](../decisions/0037-decision-and-project-documentation-workflow/revision-009.md): a lineage becomes one flat file with a revision log, a pending revision is a copy beside it, and the records that are not decisions leave the set. It is staged because the tooling has to read the new form before any record is in it, the conversion is a change of its own that can be reverted alone, and the records that leave are each read before they go.

## Scope

In: the loader, the checks, the generators and the site that read decision records; the README, the two templates and `AGENTS.md`; every record, link and project pin that names a revision file; the 12 records read for demotion (0025, 0036, 0069, 0070, 0086, 0087, 0088, 0105, 0106, 0124, 0125 and 0126), the two that become explorations (0045 and 0073) and the six read for `light` (0001, 0002, 0005, 0011, 0036 and 0038); the trimming of a Decision that restates what a topic doc owns.

Not in: what any record decided; merging one record into another; a limit on the length of a Decision; the `docs/projects/` and `docs/explorations/` forms.

## Decision

Implements [ADR 0037 revision 9 (Decision and project workflow)](../decisions/0037-decision-and-project-documentation-workflow/revision-009.md). Closing this project accepts it.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The tooling reads the flat file, the `.next.md` copy, the log and the new pins beside the directory form | Done | A flat record and a directory lineage both load, pass the drift, accepted-record, scope and retired-number checks, and appear in the generated index and the site; the README, templates and `AGENTS.md` describe the new form |
| 2 | Every lineage converts to its flat file, with its log, and every link and pin follows | In progress | No directory lineage remains except the ones stage 4 removes with the old form, `git log --follow` reaches each record's earlier revisions, and every frozen section equals the one it came from |
| 3 | The 12 records read for demotion, the two explorations and the six light candidates are settled, and the Decisions that restate a topic doc are trimmed | Not started | Each of the 20 records named in Scope has left, changed weight or stayed with a reason in the layer's message, and no reference to a deleted number resolves |
| 4 | The directory form ends | Not started | The loader, the checks and the README name no directory lineage, `superseded` or `/N`, and the checks that read them are gone with their tests |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] Every record is one `NNNN-slug.md` file, and no `revision-NNN.md` file or lineage directory remains.
- [ ] Every replaced revision has a row in its record's log with a reason, or says the reason is not recorded.
- [ ] Every link and prose mention that named a revision names the lineage file, and each prose mention of "revision N" was read.
- [ ] The decision index History view is built from the log rows.
- [ ] A rename of 0037, 0104 and 0123 to flat files still lists their earlier commits under `git log --follow`.
- [ ] The documentation checks pass on the converted tree: `pre-commit run --all-files`.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply
without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** what any record decided. A frozen section of an accepted record changes only with its log row, and the conversion changes none of them.
- **Relevant files and interfaces:** `tools/doc_scripts/doc_frontmatter.py` (the loader and the schema), `doc_graph.py`, `check_accepted_records.py`, `doc_scope.py`, `generate_doc_indexes.py` and `tools/doc_site/site.py`.
- **Required checks:** `pre-commit run --all-files`; the unit tests of `tools/tests/doc_scripts` and `tools/tests/doc_site`; `check_doc_change --push` against the base.

## Risks

- A link to a revision file carried the text of one revision. Pointing it at the current file can make a sentence false when it says what "revision 0" did; each such prose mention is read, not only rewritten.
- The log's reason for a replaced revision is written from its successor, since only 11 of the 144 revisions have notes of their own, and a reason that cannot be read says so.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
