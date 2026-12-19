---
id: ADR-NNNN                 # the lineage: one per problem; matches the file name
revision: 0                  # the current generation; raised by one with a log row for every material change once accepted
type: adr
title: "The problem, stated without naming a solution"   # the same for the life of the lineage
short: "The problem in a few words"   # one line, at most 40 characters, unique across lineages; the name a link carries and the file name's slug
solution: "This revision's answer, in one line"          # always the current answer
summary: "One line on what the problem covers; feeds the generated index"
topic: secrets-store         # one of TOPICS in tools/doc_scripts/doc_frontmatter.py
status: working              # working | approved | accepted | abandoned | retired
# relies_on:                 # this record's reasoning holds only while that lineage's boundary does; each entry needs a reason
#   - adr: ADR-NNNN
#     reason: "The boundary or invariant presupposed"
# former_ids: [ADR-NNNN]     # numbers retired into this lineage
---

# NNNN. Problem title

## Problem

What has to be true, independent of any solution. If the problem itself changes, that is a different lineage, not a new revision.

## Context

Constraints, requirements, and facts a reader needs, with no narration of how they were found. If the decision follows from a threat model (adversary, asset,
attack path), give it its own bold-labeled paragraph.

## Decision

The solution, stated plainly: why, not how. How a command, a check or a file works is in the topic doc this links; do not restate it.

## Alternatives considered

Every option that lost, in any revision, and the decisive reason each lost.

## Assumptions

Open entries only: conditions that must hold for this decision to be valid. Delete this heading once none remain. A record can't be `approved` while any
entry is here.

- **Claim:** …
  **Breaks if wrong:** …
  **Checked by:** a spike, reading code, or a named event.

## Consequences

What this costs or leaves unresolved, including accepted risk. Link the topic doc(s) that describe the resulting behavior.

## Invariants

Properties that stay true regardless of how this is implemented.

## Non-goals

What this deliberately doesn't solve.

## Validation

What keeps the invariants true after acceptance: a test, a CI check, an operational signal. Omit if nothing does.

## Reconsideration triggers

Evidence that should prompt a new revision, not a schedule. Omit if none.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | | The first solution. | |
