---
id: PROJ-decision-workflow-tooling
title: "Decision workflow tooling"
type: project
status: building
blocked: false
summary: "Derive the links between decisions from their text, remove the `narrows` and `related` fields, make a project declare its initiative when it is added, and add the helper that lists a draft decision's siblings, then accept the decision."
decision: ADR-0037/8
allowed_paths:
  - tools/doc_scripts/**
  - tools/doc_site/**
  - tools/tests/doc_scripts/**
  - tools/tests/doc_site/**
  - docs/decisions/README.md
  - docs/decisions/TEMPLATE.md
  - docs/decisions/TEMPLATE-light.md
  - docs/decisions/*/revision-*.md
  - docs/projects/README.md
  - docs/projects/TEMPLATE.md
  - docs/topics/documentation/**
  - docs/topics/engineering/ci/pipeline.md
sweep_terms:
  - narrows
  - Narrowed by
  - '"related"'
  - 'related:'
---

# Decision workflow tooling

Puts the workflow of [ADR 0037 revision 8 (Decision and project workflow)](../decisions/0037-decision-and-project-documentation-workflow/revision-008.md)
into practice. It is staged because the field removal needs the derived links to exist first, and the grouping check and
the helper are separate changes that neither need nor feed the other. Each stage is one pull request.

## Scope

- The decision index and each decision page show the lineages a lineage cites and the lineages that cite it, built by the
  generator from the links in each lineage's current revision.
- The `narrows` and `related` fields go from decision revisions: their validation, the "Narrowed by" and "Related" notes,
  the graph checks, the templates and the README sections, and the entry in each of the 128 revisions that carries one.
  A `relies_on:` entry replaces a `narrows` only where the older lineage has an `accepted` revision and the narrowing
  lineage's reasoning holds only while the older boundary does.
- A project doc declares exactly one of `super_project:` and `standalone:`. The check that runs when a project doc is
  added fails neither, both, and `standalone:` beside a `depends_on` link or a shared `decision:` or `also_implements:`
  lineage. The generated views group `standalone:` projects with the reason beside each.
- A helper that lists a draft lineage's same-topic siblings, named in item 4 of the checklist before a lineage.
- The topic docs that describe each, written with the stage that changes it.

Not in scope:

- `relies_on:` and the reliance check, which [ADR 0080 revision 1 (Reliance on working decisions)](../decisions/0080-approved-decisions-resting-on-unfinished-ones/revision-001.md)
  changes in a single change of its own.
- An exploration's `related:`, which names the lineages the question bears on and has no text to derive them from.
- A project doc already in the tree. The four without an initiative are decided by the maintainer, outside the check.
- Merging or demoting accepted records, and a requirement that a lineage cite its nearest sibling.

Not in: `docs/explorations/`, whose `related:` stays, which `tools/doc_scripts/doc_explorations.py` reads and keeps. Every other hit of a sweep term is the plain word with no connection to a decision revision's fields: `.github/`, `ansible/`, `docker/openbao/watcher/rotation_read_watcher.py`, `tools/ci/`, `tools/cloud_credentials/`, `tools/tests/ci/`, `tools/tests/land_series/`, `tools/tests/network_checks/`, `tools/tests/openbao_utils/`, `tools/tests/progress_log/`, `docs/topics/disaster-recovery/backup.md`, `docs/topics/engineering/agent-review.md`, `docs/topics/monitoring/gatus.md`, `docs/topics/security/cloud-credentials/scoping.md`, `docs/topics/services/lldap.md` and `docs/topics/testing/`.

## Decision

[ADR 0037 revision 8 (Decision and project workflow)](../decisions/0037-decision-and-project-documentation-workflow/revision-008.md),
`approved`. It supersedes revision 7, which becomes `superseded` when this project closes.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Cites and cited by | In progress | The generator builds, for each lineage, the lineages its current revision links and the lineages whose current revision links it, counting a link to any revision, and the decision index and each decision page show both beside the existing notes; unit tests over fixture lineages cover a link to a superseded revision, a lineage that cites nothing, and a link in a section a superseded revision no longer keeps; the topic doc that describes the pages names the two views. Nothing is removed. |
| 2 | Remove `narrows` and `related` | Not started | `check_doc_drift.py` fails a revision that carries `narrows:` or `related:` as a field that no longer exists, and passes on the tree with no revision carrying either; the validation, the two index notes, the graph checks, the templates and the README sections are gone; the frontmatter and graph tests drop the two fields and test the failure; each `narrows` entry is replaced by a `relies_on:` entry only where the rule above allows, and `check_accepted_records.py` passes, so no frozen section changed. |
| 3 | The grouping check | Not started | `check_project_start.py` fails an added project doc that declares neither or both of `super_project:` and `standalone:`, and a `standalone:` doc with a `depends_on` link to another project or a `decision:` or `also_implements:` lineage another project names, with a message that names the signal and the two ways out; it passes a doc that joins an initiative, one that forms an initiative with an unlabelled project in the same change, and a `standalone:` doc with no signal; a project doc already in the tree is not judged; the generator groups `standalone:` projects with their reason; the frontmatter tests accept the field; the projects README and the template state the declaration. |
| 4 | The sibling helper | Not started | A helper reads a draft revision 0, ranks the lineages of its `topic:` by the words their `short`, `summary` and Problem share with it, leaves out those the draft cites, and prints the top few with their summaries; its tests rank only same-topic lineages, leave out a cited one and change no file; it runs in no hook and no CI job; item 4 of the checklist before a lineage names it and the pipeline page lists it with the other `suggest_` helpers. |

Stage status is `Not started`, `In progress`, or `Done`. Stages 3 and 4 need nothing from each other and may follow stage 1 in either order; stage 2 follows stage 1.

## Acceptance criteria

- [ ] The decision index and every decision page show what a lineage cites and what cites it, from the text alone.
- [ ] No revision carries `narrows:` or `related:`, and one that does fails the drift check.
- [ ] A project doc added with neither or both of `super_project:` and `standalone:` fails, and so does `standalone:` beside a `depends_on` link or a shared decision lineage; a project doc already in the tree is left alone.
- [ ] The helper lists the same-topic siblings of a draft that it does not cite, changes no file, and runs in no hook or CI job.
- [ ] Each behaviour is described in a topic doc.
- [ ] ADR 0037 revision 8 is `accepted`.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply
without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** `relies_on:`, the reliance check and ADR 0080; a frozen section of any `accepted` revision, since stage 2 edits their metadata only; a project doc already in the tree; an exploration's `related:`.
- **Relevant files and interfaces:** `tools/doc_scripts/` (`doc_frontmatter.py`, `doc_graph.py`, `generate_doc_indexes.py`, `check_project_start.py`, `doc_start.py`, `suggest_adr_consolidation.py` for the shape of a helper), `tools/doc_site/site.py`, their tests under `tools/tests/`, `docs/decisions/README.md` and the two templates, `docs/projects/README.md` and its template, and the topic docs under `docs/topics/documentation/`.
- **Required checks:** `pre-commit run --all-files`; `uv run pytest` from `tools/`.

## Risks

- Stage 2 edits 128 revisions at once. The change is mechanical and its check is the drift check, but it is a large diff to review; cutting it by lineage range is a split to consider if review needs it.
- A citation anywhere in a revision counts, so a lineage mentioned in passing shows as cited. The views show a true link, not a judged one.

## Open items

None.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
