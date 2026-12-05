---
id: EXP-adr-merge-need
title: "Why do decision records need merging after the fact, and could they be created so that they never do?"
type: exploration
status: open
summary: "Whether the merge, demote and retired-number machinery repairs a gap at record creation that a search step could close, or whether records should simply be kept whole, and which of the machinery stands either way."
topic: documentation-process
related: [ADR-0037]
---

# The question

[ADR 0037](../decisions/0037-decision-and-project-documentation-workflow/revision-005.md) gave accepted records three ways to get smaller (condense, merge, demote) and built checks, a ledger and helper scripts to make each safe. Merging repairs something that went wrong when the records were created: several records were written that later read as one. Could that be caught when a record is created, so that no merge is needed later? And if it could, how much of the machinery goes with it?

## What bears on it

**Why records were merged.** Revision 4 of ADR 0037 stated the problem in its Context. That revision is now cut to its frozen sections, so only git holds the text. It names three things: several records "have turned out to be one problem" and supersession is one-to-one, so they could not be merged; some accepted records were "mostly a table of moved files" and the corpus had grown to "several times the length of all project docs together"; and a project that waits on a `working` revision could not be withdrawn. Merging answers the first two. The third was a separate fix and is closed.

**What was merged.** Eight lineages (0104 to 0111) were written by merging, in six commits made on the day revision 4 was accepted, folding 17 numbers. The folded records are narrow decisions on one question stated per case: which client library for the cloud-provider API, for OpenBao and for S3 storage; where repo tooling lives and where the OpenBao scripts live; where the interactive `bao` session runs and how an operator reaches the CLI; whether a release checksum and whether an image digest is the publisher's; cloud credential expiry, the OCI credential and the R2 token. They were not duplicates, since each decided a different case. In the first groups the later record was written while an earlier one on the same question already stood, since numbers are issued in order.

**What existed to prevent it.** The README's checklist before creating a lineage was in place before any merge. It asks whether the problem is stated without a solution, whether a different solution could answer it, and whether replacing the solution would replace the whole record. It does not ask whether a lineage on the same problem already exists, and nothing searches for one. The only search is after the fact: [`suggest_adr_consolidation.py`](../../tools/doc_scripts/suggest_adr_consolidation.py) ranks pairs whose title, summary and Problem share words.

**What is left to merge.** The report lists three records that read as implementation detail, one pair with 21% of its words in common and no cluster. Two of the three records are themselves products of the sweep. There was one sweep, and the backlog since is small.

**What the practice costs.** Source plus tests, in lines: the merge link rewriter about 510, the retired-number scan about 410, the consolidation report about 420, the removed-numbers ledger about 150. The README carries the compaction sections and a table of eleven pairs read and kept apart, which the report lists again whenever a record changes status. Each merge needs `Editorial-Fix` trailers for the frozen sections it touches. The commit that added the rewriter says merging by hand "left stale references that later passes had to find".

**Use of the rest.** `removed.md` has no rows, so demote has never been used. Lettered candidates were used once (ADR 0044) and no decision introduced them; [explorations](README.md) now hold competing options. The only stated reason for compacting at all is the README's: "the decision corpus only grows unless records are made smaller on purpose". The decision corpus is about 14,000 lines in 138 revision files, of which superseded revisions, which the cut shrinks, are about 1,500.

**Elsewhere.** Published ADR guidance keeps an accepted record whole and records a change as a new record that supersedes it ([AWS](https://docs.aws.amazon.com/prescriptive-guidance/latest/architectural-decision-records/best-practices.html)); none of what was read describes merging or deleting accepted records.

**Where it touches the other question.** The retired-number scan, the removal rule and the consolidation helpers are checks, so whether they stay is also part of [what holds each rule](rule-enforcement-split.md). This question comes first: its answer decides which of them exist to be weighed.

**Not known.** Whether another sweep is needed, since this history holds one. Whether a word-overlap signal would have flagged the pairs that were merged, which can be tried by running it on the records as they stood before the sweep.

## Options

1. **Keep the practice and the machinery.** Merge when the report lists a cluster. Costs the code above, the ledger and the table, and each merge is manual work.
2. **Prevent it at creation and retire the merge path.** Before a new lineage, search the lineages of its topic, name the nearest, and say why the new case is not a revision of one of them. A new case of an existing question is then a new revision of that lineage, and a new lineage only where the existing one would not stand. The search can be a step in the checklist, a helper that reuses the report's word-overlap signal on a draft's title and summary, or a read-only reviewer. It costs a search on every new lineage, and it cannot catch two questions that only turn out to share an answer once both are built. A word-overlap signal suggests and does not decide.
3. **Keep records whole and never merge.** Supersede and keep both. The cut of superseded revisions stops too: it is a condensing, and revision 4's own reconsideration trigger names the risk that a condense "loses reasoning that a later reader needed". Costs a corpus that only grows and readers who follow supersession chains. No ledger, scan or rewriter is needed.
4. **Prevent it at creation and keep a manual merge path with no tooling.** Merging is by hand with `former_ids` and no scan. The stale references the tools were written to catch come back.

Whichever is chosen, lettered candidates, demote with its ledger, and the table of pairs kept apart serve no live need. The renumber helper for patch series that add the same lineage number is a separate question: its commit says a collision "can" happen, and the drift check already fails a duplicate number.

## Leaning

Option 2, with option 3 as the fallback if the creation step does not hold. Retire lettered candidates and demote now. Keep the merge tooling only until the creation step has run for a while. What would change it: the report keeps listing clusters of records written after the step, or a merge turns out to be needed that a search at creation could not have shown.
