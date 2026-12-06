---
id: ADR-0037
revision: 6
type: adr
title: "Recording decisions, tracking execution, and keeping docs true"
short: Decision and project workflow
solution: "Accepted records stay whole and a new case of an existing question is a new revision of its lineage, checked when a lineage is created, so records are no longer merged or demoted"
summary: "How a new decision finds the lineage it belongs to before a new one is made, and what that does to merging, demoting and lettered candidates."
topic: documentation-process
status: working
supersedes: 5
related: [ADR-0061, ADR-0080, ADR-0082]
---

# Checking for a sibling before a lineage, and keeping accepted records whole

## Context

Revision 4 gave accepted records three ways to get smaller: condense, merge and demote. Merging was used in one sweep that wrote eight lineages (0104 to 0111) from 17 numbers. The folded records each decided one case of one question, such as which client library a service uses, and the later record of each group was written while an earlier one on the same question already stood.

**Finding a sibling was not what failed.** In all nine later records of that sweep, the record already cited an earlier sibling in `related:` or in prose. The checklist before creating a lineage asks whether the problem is stated without a solution, whether a different solution could answer it, and whether replacing the solution replaces the whole record. It does not ask whether the cited sibling is the same question.

**A word-overlap search would not have caught them.** Run on the records as they stood before each merge, the overlap signal of the consolidation report flagged one of the eight groups, at 32% against a limit of 19%. The other seven scored 0% to 12%. Compared by title and summary alone, which is all a draft has, the nearest sibling scored 0% to 17% and ranked first in five of nine cases, in the top three in seven, and twelfth in two. Of the 12 pairs the report listed before the sweep, one became a merge.

**The lineages written since do not repeat it.** Six that cite an earlier sibling each state a problem the sibling's Problem does not: 0114 (landing from a phone, with no standing power over `main`) against 0112 (the maintainer's own tool), 0123 (preparing a series) against 0112 (landing one), 0124 (cores per Molecule leg) against 0115 (balancing the shard table), 0125 (the shape of roles) against 0124, and 0126 (testing a playbook's own tasks) against 0125. Replacing the solution of any of them leaves its sibling standing. 0118 (the title of a layer's pull request) is the nearest: it adds a field to the series file that 0112 defines, and it is a small enough choice to be a topic doc, which the Weights rule already covers.

**What merging cost against what it saved.** The sweep reduced the decision directory by about 770 lines, 5% of the corpus. The rewriter, the retired-number scan, the report and the removed-numbers ledger are about 1,500 lines with their tests, and the README carries the compaction sections and a table of eleven pairs read and kept apart. Demote has never been used and the ledger has no rows. Lettered candidates were used once, before explorations existed to hold competing options.

## Decision

Everything in revisions 0 to 5 stands except where this revision says otherwise.

**A sibling is checked when a lineage is created.** The checklist before creating a lineage gains a fourth item: name the nearest existing lineage the new record cites or would cite, and say why the new case is not that lineage's problem. A new case of a question an existing lineage answers is a new revision of that lineage, which carries every Decision point, Invariant, Non-goal and trigger of the earlier revision it supersedes and adds the case. A new lineage is opened only where the existing one would stand unchanged. The decisions README states that a revision may add a case as well as replace a solution.

**Accepted records are not merged or demoted.** Merge and demote leave the list of compacting operations. An accepted record stays whole, and a change to what it decided is a new revision that supersedes it. Condense is unchanged. The cut of a superseded revision to its frozen sections, which revision 5 made part of superseding, stands, and it is what keeps the revisions this rule adds small.

**Lettered candidates have no new use.** Competing options live in an exploration until one is chosen. A lineage that already has lettered candidates keeps them until its generation is decided.

**The machinery for the retired operations is removed by a project.** The project removes the merge link rewriter and its tests, the similar-problem and tight-cluster signals of the consolidation report with the table of records kept apart, the removed-numbers ledger with demote, and the code that reads lettered candidates once none remains. It keeps the retired-number scan and its hook, `former_ids` and the generated index entries for the 17 numbers already retired, the frozen-section guard, the check that an accepted lineage does not leave the tree, and the helper that renumbers lineages in a patch series. Until the project lands, the tools stay in place and are not used to merge.

## Alternatives considered

- **Keep the practice and the machinery.** Costs the code and the table for a sweep that is done, and a merge stays manual work. Rejected.
- **A helper that ranks a draft's title and summary against existing records.** It would have put the sibling in the top three in seven of nine cases and missed two, and the author had already cited the sibling in all nine, so it adds nothing the author lacked. Rejected.
- **Keep records whole with no creation step, and stop cutting superseded revisions.** Costs a corpus that only grows and readers who follow supersession chains. Stopping the cut would keep Context that a successor already carries. Rejected for the creation step and for keeping the cut.
- **Prevent at creation and keep a manual merge with no tooling.** The stale references the rewriter and the scan were written to catch come back. Rejected.
- **Drop the retired-number scan with the rest.** It guards a closed set of 17 numbers that a series written against an older tree can still cite, and it costs nothing to run. Rejected for now.

## Assumptions

- **Claim:** A checklist item is enough to stop a new lineage being opened for a case of a question a cited sibling already answers.
  **Breaks if wrong:** Lineages keep being opened beside a cited sibling, and the step needs a reviewer that reads Problems and Decisions, such as a read-only subagent, as well as the checklist.
  **Checked by:** reading the lineages created after this revision is accepted, against the lineages they cite.

## Consequences

- Lineages that carry several cases grow by revision, and each superseded revision is cut to its frozen sections.
- The records kept apart need no table, since nothing reports them.
- Removing the machinery is a project that waits on this revision being `approved`.
- [`docs/decisions/README.md`](../README.md) states the creation step and drops the compacting sections it no longer needs.

## Invariants

- A new case of a question an existing lineage answers is a revision of that lineage unless that lineage would stand unchanged.
- An accepted revision's Problem, Decision, Invariants, Non-goals and triggers change only by a new revision, or not at all.
- A number is never reused, and a retired number is never cited.

## Non-goals

- A way to find a sibling that shares no words with the draft.
- Compacting accepted records beyond condensing in place and cutting a superseded revision.
- Changing the renumbering of lineages added by a patch series.

## Validation

- The retired-number scan and the check that an accepted lineage stays in the tree keep the corpus whole.
- The drift check fails a superseded revision that keeps more than its frozen sections.

## Reconsideration triggers

- Records written after this revision still open a new lineage for a case of a question a cited sibling answers.
- A merge turns out to be needed that a check at creation could not have shown.
- A new revision per case makes a lineage's Decision too long to read.

## Revision notes

Revision 6 changes the compacting rules of revision 4: merge and demote are retired, a creation-time check is added, and lettered candidates have no new use. The cut of superseded revisions from revision 5 stands.
