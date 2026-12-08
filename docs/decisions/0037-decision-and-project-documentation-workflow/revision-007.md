---
id: ADR-0037
revision: 7
type: adr
title: "Recording decisions, tracking execution, and keeping docs true"
short: Decision and project workflow
solution: "A project's size and the number of active projects are judged by the maintainer when a plan is confirmed, and no check warns about either"
summary: "How a project is sized and how much work is open at once, once the warnings that prompted a review of both are gone."
topic: documentation-process
status: superseded
supersedes: 6
superseded_by: 8
---

# Judging a project's size and the open work in review, not in a warning

## Decision

Everything in revisions 0 to 6 stands except where this revision says otherwise.

**No check warns about a project's size.** The rules of [`docs/projects/README.md#sizing-a-project`](../../projects/README.md#sizing-a-project) stay as the guidance a plan is judged against. They are applied by the maintainer who confirms the plan and by a reviewer, as before. The drift check no longer prints a size warning, and the project start check no longer prints one for a stage added after building starts.

**No check warns about the number of active projects.** "Finished work comes before new work" stays as guidance in [`docs/projects/README.md`](../../projects/README.md). The generator prints no warning and the consolidation report has no section on it.

The start gates of revision 5 are unchanged: a project builds only on an approved decision and a confirmed plan, and its scope is fixed when building starts.

## Invariants

- No check reads a project's stage count, its place in a `depends_on` chain, a stage's prose or the number of active projects.
- The start gates of revision 5 hold: no project builds on a decision that is not `approved` or on a plan that is a draft, and a project's scope changes after building starts only by a widening pull request that merges first, or at close.

## Non-goals

- A check that fails or warns on a project's size or on how many projects are active. Size is a review.
- A priority for projects. ADR 0082 stands.

## Reconsideration triggers

- A project is merged or split after it has built, for a reason a size rule would have shown at its start.
- More projects are active than the maintainer can review, with work left unfinished while new work starts.
