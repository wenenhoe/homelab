---
id: EXP-agent-decision-edits
title: "How should the limit on what an agent may edit in an approved or accepted decision be held?"
type: exploration
status: open
summary: "Whether the rule that an agent may only append an assumption, add a diagram or table, or fix a link's short name should be checked by a script, narrowed to what is checked, or left to the maintainer's reading."
topic: documentation-process
related: [ADR-0037]
---

# The question

[`docs/decisions/README.md`](../decisions/README.md#assumptions) says an agent may append an open assumption and set an `approved` revision back to `working`, add a diagram or table, or add or correct a short name in a link's text, "and nothing else" to an `approved` or `accepted` revision. The projects README ties it to whoever is implementing a project, who stops and hands a changed Decision to a human instead of improvising. Only part of the rule is held by a script. Should the rest be checked, the rule be narrowed to what is checked, or the gap be left to review?

## What bears on it

**What is held today.** The frozen-section check holds `accepted` and `superseded` revisions: the title, the one-line solution, and the Problem, Decision, Invariants, Non-goals and Reconsideration triggers sections. A change to one fails unless a commit carries an `Editorial-Fix:` trailer naming the file; at commit time it only warns, and CI and the push stage fail it. It does not hold an `approved` revision at all, and it does not hold Context, Alternatives, Consequences, Validation or the revision notes of an `accepted` one. Condensing an `accepted` revision is "the maintainer's, never an agent's", and nothing checks who did it. An open assumption blocks approval and a project building on it.

**Who the rule binds is not visible in a commit.** Every commit is authored as the maintainer and carries a model trailer, so nothing in a commit or a diff says whether the maintainer asked for the edit. `Editorial-Fix:` is written by whoever commits, so it records a claim and is not a permission. The project-scope check lets a project change its own decision revisions, so it does not bound an implementing agent either.

**What the history shows.** Across the history, 331 commits edited an `approved` or `accepted` revision, in 520 revision-edits. Of those carrying a Claude trailer, with no status change and no `Editorial-Fix:` trailer, 56 touched a frozen part of an `accepted` revision and 55 another section of one; for `approved` revisions the figures are 60 and 43. Most are probably legitimate: the README lets a revision change in place while it is `approved`, a drafting session works at the maintainer's direction, and a sweep that merged records rewrote the references it found in revisions that cited the merged numbers. A count also includes edits made before the rule existed, and one commit editing two sections counts in both. The history cannot separate an agent acting alone from one the maintainer asked, which is the difficulty.

**What gates an edit now.** Every series is landed only after the maintainer's confirmation, typed or given with `--yes`; nothing records whether it was read. The review criteria never count a markdown file, so a change to a decision never recommends a review by itself. There are about 90 revisions in the two states, 73 `accepted` and 17 `approved`.

**What exists to carry a check.** [`agent-review.md`](../topics/engineering/agent-review.md) has checklists for `repo-reader` and none for records. The convention on [what a check must earn](../topics/engineering/conventions.md#what-a-check-must-earn) names an agent-safety rule as a guardrail and sends a fuzzy or rare rule to a reviewer.

**Not known.** Whether any edit changed what a record decided without the maintainer's asking; whether the rule is meant for an implementing agent only or for any agent; and whether a diff check can tell an appended assumption from other text without parsing the section.

## Options

1. **Leave it as prose.** The maintainer's reading of each series is the gate. Costs nothing; the rule stays stricter than its enforcement and unmeasured.
2. **Narrow the rule to what is held.** State that an agent does not change a frozen part of an `accepted` revision without the trailer, as checked, and that the rest is decided by the maintainer's reading; drop "nothing else" for `approved` revisions, where a material edit in place is allowed to anyone. Costs the agent-safety statement for `approved` revisions, which nothing enforces now.
3. **Check it.** A script compares an `approved` or `accepted` revision with its base and fails a change outside the allowance unless a trailer names the file, as `Editorial-Fix:` does. Costs code and tests in a suite being trimmed; the trailer is self-declared, so the check records that an agent said so and does not decide whether it should have; and parsing an assumption entry or a diagram out of a section is fragile.
4. **Read it before delivery.** Add a checklist for records to `agent-review.md`: a change outside the allowance to an `approved` or `accepted` revision is reported with the line. Costs a spawn and the reviewer's noise; it sees the diff and not the instruction behind it.

## Leaning

Option 2 for `approved` revisions, where the rule has no enforcement and the README already allows a material edit, and option 4 for non-frozen parts of `accepted` ones, since a reviewer reads what the script cannot decide. Option 3 only if a change to what a record decided is found to have slipped through. What would change it: such a change is found, or more than one person starts landing series.
