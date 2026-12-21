---
id: PROJ-candidate-fetch-hosts
title: "Fetch hosts for candidate tools"
type: project
status: building
blocked: false
summary: "Let the fetch host list name a decision that is not yet accepted or an open exploration instead of a component, and fail the entry when that record ends, then accept the decision."
decision: ADR-0122/next
allowed_paths:
  - tools/doc_scripts/doc_fetch_hosts.py
  - tools/tests/doc_scripts/test_doc_fetch_hosts.py
  - docs/topics/engineering/hosted-sessions.md
  - docs/topics/documentation/doc-checks.md
  - docs/explorations/fetch-hosts-for-*.md
standalone: "A change to how the fetch host list is checked; no depends_on link or other project names ADR 0122, so nothing ties it to another project."
---

# Fetch hosts for candidate tools

Puts the candidate host that [ADR 0122 (Where coding-agent work runs)](../decisions/0122-where-coding-agent-work-runs.md)
revision 3 decides into the check of the fetch host list. It is one stage because the form of an entry and the check
that ends it are the same change, and a project because the revision is accepted by the change that closes it.

## Scope

- The two new forms of `for` in the fetch host list, a decision and an exploration, and the check that an entry
  of either names a record that still stands: a decision that is `working` or `approved`, or an exploration that exists.
- The failure that ends such an entry when its record is accepted, abandoned, retired, superseded or deleted, so the
  host leaves with the question.
- The description of the forms in the host table's topic doc and in the drift-check doc.

Not in scope: any host entry. Naming a host is the maintainer's decision and each is its own change to the list.

## Decision

[ADR 0122 (Where coding-agent work runs)](../decisions/0122-where-coding-agent-work-runs.md), revision 3, a pending copy.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The candidate forms and the end of a record | In progress | `fetch_host_errors` accepts a `for` that names a decision or an exploration that stands, fails one whose record has ended or never existed, and the doc of the check and the table's topic doc describe both forms, with a unit test for each case. |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] An entry whose `for` names a `working` or `approved` decision, or an exploration that exists, passes.
- [ ] The same entry fails once the decision is accepted, abandoned, retired or superseded, or the exploration is deleted.
- [ ] An entry that names a record that never existed fails.
- [ ] No host is added to the fetch host list.
- [ ] ADR 0122 revision 3 is `accepted`.

## Agent handoff

Stop conditions are in [`README.md#stop-conditions`](README.md#stop-conditions); they apply without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** the fetch host list itself and the table of hosts in the topic doc; the guard that reads the list;
  any decision revision other than ADR 0122's own.
- **Relevant files and interfaces:** `tools/doc_scripts/doc_fetch_hosts.py` and its tests, `load_lineages` in
  `tools/doc_scripts/doc_frontmatter.py` for a lineage's state.
- **Required checks:** `pre-commit run --all-files`; `uv run pytest` from `tools/`.

## Open items

None.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
