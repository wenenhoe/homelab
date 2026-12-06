---
id: ADR-0037
revision: 7
type: adr
title: "Recording decisions, tracking execution, and keeping docs true"
short: Decision and project workflow
solution: "A project's size and the number of active projects are judged by the maintainer when a plan is confirmed, and no check warns about either"
summary: "How a project is sized and how much work is open at once, once the warnings that prompted a review of both are gone."
topic: documentation-process
status: accepted
supersedes: 6
related: [ADR-0061, ADR-0080, ADR-0082]
---

# Judging a project's size and the open work in review, not in a warning

## Context

[What a check must earn](../../topics/engineering/conventions.md#what-a-check-must-earn) says a warning that never fails is made to fail or removed. Revisions 4 and 5 added three warnings that never fail, each a prompt for the maintainer to review: a limit on the projects that are `building` or `de-risking`, a set of size rules for a project doc (one stage, more than six, chained by `depends_on`, a stage that waits on another project in prose), and a stage added to a project that is already building.

None of the three has been shown to change what anyone did:

- **The size rules.** One warning fires today, for a pair of projects that name one revision and are chained by `depends_on`. Neither of their docs changed after 2026-11-23 and the warning stayed. The rule's own exception, a reason from outside the work, is one a script cannot see, so the warning repeats until a reviewer decides, which is what the maintainer does when a plan is confirmed. The one fall in the count, on 2026-12-07, came from two projects closing together.
- **A stage added after building starts.** It prints only in the commit hook and is kept nowhere, and no commit that acted on one was found.
- **The limit on active projects.** Counted at each merge to `main` that touched a project doc since 2026-10-01, the most projects at `building` or `de-risking` at once was 15, which is the limit and not over it, and it is 9 today. The warning has never fired.

Making any of them fail needs what the checks cannot decide: an exemption field for the size rules, and a cap that nothing has shown is needed. The maintainer's confirmation of a plan already judges size, and [ADR 0082](../0082-choosing-which-project-to-take-up-next/revision-002.md) leaves the order of work to the maintainer.

## Decision

Everything in revisions 0 to 6 stands except where this revision says otherwise.

**No check warns about a project's size.** The rules of [`docs/projects/README.md#sizing-a-project`](../../projects/README.md#sizing-a-project) stay as the guidance a plan is judged against. They are applied by the maintainer who confirms the plan and by a reviewer, as before. The drift check no longer prints a size warning, and the project start check no longer prints one for a stage added after building starts.

**No check warns about the number of active projects.** "Finished work comes before new work" stays as guidance in [`docs/projects/README.md`](../../projects/README.md). The generator prints no warning and the consolidation report has no section on it.

The start gates of revision 5 are unchanged: a project builds only on an approved decision and a confirmed plan, and its scope is fixed when building starts.

## Alternatives considered

- **Make the size rules fail.** One of the rules is a chain whose exception, a reason from outside the work, no script can see, so a failing check needs a field that says so. That is a new mechanism for a judgment the maintainer already makes. Rejected.
- **Make the limit fail.** Nothing has been over it, so it would change no run, and a hard cap on a count the maintainer already sees in the planning view has no failure behind it. Rejected.
- **Keep the warnings with a stated reason.** None of them has prompted a change, so there is no reason to state beyond the habit of seeing them. Rejected.

## Consequences

- A project's size, its chains and the number of open projects are read by a person, from the plan and the planning view, with no script pointing at them.
- The size rules, the added-stage rule and the limit are no longer code, tests or doc rows.
- A project that is badly sized is found when its plan is confirmed or in review, or not by a check.

## Invariants

- No check reads a project's stage count, its place in a `depends_on` chain, a stage's prose or the number of active projects.
- The start gates of revision 5 hold: no project builds on a decision that is not `approved` or on a plan that is a draft, and a project's scope changes after building starts only by a widening pull request that merges first, or at close.

## Non-goals

- A check that fails or warns on a project's size or on how many projects are active. Size is a review.
- A priority for projects. ADR 0082 stands.

## Validation

- The start check's tests keep failing a start without an approved decision, a confirmed plan or a scope, and a narrowing of a building project's scope.

## Reconsideration triggers

- A project is merged or split after it has built, for a reason a size rule would have shown at its start.
- More projects are active than the maintainer can review, with work left unfinished while new work starts.

## Revision notes

Revision 7 removes the warnings that revisions 4 and 5 added: the limit on active projects, the size rules and the stage added after building starts. Revision 5's Non-goal that size is "a warning and a review" now reads that size is a review. The guidance on sizing and the start gates stand.
