---
id: ADR-0037
revision: 6
type: adr
title: "Recording decisions, tracking execution, and keeping docs true"
short: Decision and project workflow
solution: "Accepted records stay whole and a new case of an existing question is a new revision of its lineage, checked when a lineage is created, so records are no longer merged or demoted"
summary: "How a new decision finds the lineage it belongs to before a new one is made, and what that does to merging, demoting and lettered candidates."
topic: documentation-process
status: superseded
superseded_by: 7
supersedes: 5
related: [ADR-0061, ADR-0080, ADR-0082]
---

# Checking for a sibling before a lineage, and keeping accepted records whole

## Decision

Everything in revisions 0 to 5 stands except where this revision says otherwise.

**A sibling is checked when a lineage is created.** The checklist before creating a lineage gains a fourth item: name the nearest existing lineage the new record cites or would cite, and say why the new case is not that lineage's problem. A new case of a question an existing lineage answers is a new revision of that lineage, which carries every Decision point, Invariant, Non-goal and trigger of the earlier revision it supersedes and adds the case. A new lineage is opened only where the existing one would stand unchanged. The decisions README states that a revision may add a case as well as replace a solution.

**Accepted records are not merged or demoted.** Merge and demote leave the list of compacting operations. An accepted record stays whole, and a change to what it decided is a new revision that supersedes it. Condense is unchanged. The cut of a superseded revision to its frozen sections, which revision 5 made part of superseding, stands, and it is what keeps the revisions this rule adds small.

**Lettered candidates have no new use.** Competing options live in an exploration until one is chosen, and the code that reads lettered candidates is removed.

**The machinery for the retired operations is gone.** The merge link rewriter and its tests, the similar-problem and tight-cluster signals of the consolidation report with the table of records kept apart, and the removed-numbers ledger with demote are removed. The retired-number scan and its hook, `former_ids` and the generated index entries for the 17 numbers already retired, the frozen-section guard, the check that an accepted lineage does not leave the tree, and the helper that renumbers lineages in a patch series stay.

## Invariants

- A new case of a question an existing lineage answers is a revision of that lineage unless that lineage would stand unchanged.
- An accepted revision's Problem, Decision, Invariants, Non-goals and triggers change only by a new revision, or not at all.
- A number is never reused, and a retired number is never cited.

## Non-goals

- A way to find a sibling that shares no words with the draft.
- Compacting accepted records beyond condensing in place and cutting a superseded revision.
- Changing the renumbering of lineages added by a patch series.

## Reconsideration triggers

- Records written after this revision still open a new lineage for a case of a question a cited sibling answers, which adds the read-only reviewer to the step.
- A merge turns out to be needed that a check at creation could not have shown.
- A new revision per case makes a lineage's Decision too long to read.
