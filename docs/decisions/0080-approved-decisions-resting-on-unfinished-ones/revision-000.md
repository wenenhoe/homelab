---
id: ADR-0080
revision: 0
type: adr
title: Approved decisions that rest on unfinished ones
short: Reliance on working decisions
solution: A declared reliance between decisions, checked as a warning that names every approved or accepted revision whose boundary still rests on a working one
summary: How an approved decision's dependence on a decision that is still being worked out is recorded and surfaced, so the boundary it presupposes cannot change unnoticed.
topic: documentation-process
status: superseded
superseded_by: 1
related: [ADR-0037, ADR-0044, ADR-0053, ADR-0058]
---

# 0080. Approved decisions that rest on unfinished ones

## Problem

A decision can be approved while a boundary it presupposes is still being
decided in another lineage. The approved decision's invariants then hold only
as long as that other decision does, and nothing says so or notices when it
changes.

What has to be true: when an approved or accepted revision rests on another
lineage's boundary, that reliance is recorded in a form a tool can read, and a
reliance on a revision that is not yet approved is visible to the maintainer
every time the docs are checked.

## Decision

- **A declared reliance.** An ADR revision may carry `relies_on:`, a list of
  entries with an `adr` id and a `reason` naming the boundary or invariant
  that is presupposed, in the same shape as a project's `depends_on:`. It means
  "this revision's reasoning holds only while that lineage's boundary does". It
  is not `related:`, which stays for connection without dependence. It is
  metadata, so adding it to an `accepted` revision is an editorial change.
- **What counts as met.** The reliant revision's state sets what the target
  must be. A reliant `approved` revision needs a revision of the target
  lineage that is `approved` or `accepted`. A reliant `accepted` revision needs
  one that is `accepted`, because it describes behavior that is already built.
  A `working` reliant revision is not checked, since it is not yet claiming
  anything.
- **A warning first.** An unmet reliance is printed by `check_doc_drift.py` as
  a warning that names the reliant revision, the target, the target's state and
  the reason. It does not change the exit status. A `--strict` flag, and a
  single setting for CI, turns the warnings into failures.
- **Visible where decisions are read.** The decisions index shows
  "Relies on" in a lineage's Notes with the target's state, and the projects
  index and planning table show a project whose decision has an unmet reliance
  as "rests on ADR-NNNN (working)", derived and never stored, like "waiting
  on".
- **The backlog is declared.** The approved and accepted revisions whose prose
  cites a `working` lineage for an invariant carry `relies_on:` with a reason,
  and the warnings are the list of decisions to settle. Each is settled by
  approving the target, by a revision that drops the reliance, or by removing a
  declaration that was never a reliance.
- **Failing later.** CI switches to `--strict` once the warnings are
  cleared, so a new unmet reliance fails the change that introduces it.

## Invariants

- An unmet reliance is a warning until CI is switched to `--strict`; it never
  changes a revision's state or a project's status by itself.
- `relies_on:` entries each carry a reason, and name a lineage that exists.
- The check reads declared reliance only, and never infers it from `related:`
  or from links in prose.
- A lineage never relies on itself.

## Non-goals

- Dependences between projects, which `depends_on:` covers.
- Whether the target's decision is right; only its state.
- Changing the meaning of `related:`.

## Reconsideration triggers

- The warnings are cleared: switch CI to `--strict`.
- The warnings are being ignored or are mostly noise: change what counts as
  reliance before making them fail.
- A project gate is wanted on reliance: extend the lifecycle table, in a revision.
