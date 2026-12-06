---
id: ADR-0037
revision: 5
type: adr
title: "Recording decisions, tracking execution, and keeping docs true"
short: Decision and project workflow
solution: "A project builds only after an approved decision and a confirmed plan, its scope is fixed when building starts, a project is sized to close on its own, and a superseded record keeps only what it decided"
summary: "How a project is started, scoped and sized, how a draft plan differs from a confirmed one, and what a superseded decision keeps."
topic: documentation-process
status: superseded
superseded_by: 6
supersedes: 4
related: [ADR-0061, ADR-0080, ADR-0082]
---

# Starting a project, fixing its scope, sizing it, and cutting superseded records

## Decision

Everything in revisions 0 to 4 stands except where this revision says otherwise.

**A superseded revision keeps what it decided.** The change that sets a revision `superseded` also cuts it to its frozen sections: Problem, Decision, Invariants, Non-goals and Reconsideration triggers, as written, with its frontmatter and title. The successor carries Context, Alternatives and the rest. Whoever sets the successor `accepted` makes the cut, agent or maintainer, and the drift check fails a superseded revision that keeps another section. This is part of superseding and not one of the compacting operations; compacting an `accepted` revision stays the maintainer's.

**A project builds on a settled decision and a confirmed plan.**

- Assumptions live only in the decision. No project has a stage whose work is to resolve an assumption, to spike, or to change a decision's state; those are done under the decision, and what a project shows of them is its `de-risking` status. While a decision is `working`, a project that names it is `not-started` or `de-risking` with every stage `Not started`, and its plan is a draft (`plan: draft`), which is for sizing and the roadmap and is not a commitment.
- A question with no decision is an exploration. A project with no `decision:` has no stage whose exit is writing or approving a decision.
- A project starts `building` only through the start gate: its decision is `approved`, its plan is confirmed, and its `allowed_paths` is set and complete. The plan is confirmed by a change that edits the stage table or carries a `Plan-Confirmed: <path>` trailer, which records that the draft was read against the approved decision and stands.

**Scope is fixed when building starts.**

- Every `building` project has `allowed_paths`; no project is exempt for work an agent will not touch, because all work here is agent work.
- The gate runs the checks that find what the scope is missing: the files the doc names and the files that mention each name in the doc's `sweep_terms` (the products, pins, variables and keys the project removes, renames or reshapes).
- The scope then changes only by widening, as its own earlier pull request, or by narrowing at close. A stage added after building starts is a plan revision: it is allowed while the stage is `Not started`, and its paths are widened first.
- A change that works a project doc needs no entry for the files the workflow itself edits: the topics index, the files that name a project doc the change deletes, and the NIST alignment page when it links a revision the change supersedes.

**A project is sized to close on its own.**

- A project is the smallest unit that can be finished and deleted without a stage of another project having to run first. A stage that waits on another project's work is in the wrong project: it moves, or the waiting stages become a follow-on project that `depends_on` the other. There are no stage-level dependencies.
- A stage is a change that merges together with its docs. Acceptance, a docs-only change, writing a decision and an operational run (a rollout, a drill) are not stages: acceptance is the closing checklist, docs travel with the code they describe, a decision is written under the decision, and an operational run is an acceptance criterion.
- A project declares `depends_on` for every project that must be built before it can be applied or live.
- Projects that name one revision and are chained by `depends_on` are one project unless something outside the work separates them in time, such as hardware, or another project depends on the first alone.
- A project with a single stage row is a stage of a neighbour, a single change that needs no project, or under-staged. It is fine when another project depends on it alone. More than six stages, or a second stage added after building starts, prompts a review for a split. A check warns on both and on prose that makes a stage wait on another project; none of them fails.

## Invariants

- No project builds on a decision that is not `approved` or on a plan that is a draft.
- A decision's open assumptions are recorded in the decision and nowhere else.
- A superseded revision keeps only its frozen sections.
- A project's scope changes after building starts only by a widening pull request that merges first, or at close.

## Non-goals

- Dependencies between stages of different projects.
- A priority for projects. ADR 0082 stands.
- A check that fails on a project's size. Size is a warning and a review.

## Reconsideration triggers

- Widenings continue at the rate they had before the gate.
- Draft plans are confirmed by trailer without a change to the stage table in most starts.
- Follow-on projects made by splitting accumulate with no dependency of their own.
