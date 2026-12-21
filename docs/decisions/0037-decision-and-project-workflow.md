---
id: ADR-0037
revision: 10
type: adr
title: "Recording decisions, tracking execution, and keeping docs true"
short: Decision and project workflow
solution: "A decision is one flat file per lineage with a revision log, a pending revision is a full copy beside it, behaviour stays in topic docs, and records that are not decisions leave the set"
summary: "How a decision is stored and revised, what it may hold, and how records that are not decisions leave the set."
topic: documentation-process
status: accepted
---

# 0037. Recording decisions, tracking execution, and keeping docs true

## Context

A lineage is a directory of one file per solution tried. Measured on `main` on 2026-12-19:

- **The directory form is rarely used.** 82 of 106 lineages have one revision, and 33 revisions are `superseded`, each cut to its frozen sections, so the tree keeps less of an old solution than git does. 85 of the 853 links to a revision file point at a superseded one.
- **A successor beside an accepted record is the exception, and a boundary-record one.** Nine of the ten overlaps of more than a day are records of a trust boundary, a credential or a recovery path; the rest were one series.
- **Tool and process records change fastest and hold the most behaviour.** 25 Decisions run over 500 words, and a tool record averages about one command-line flag in its Decision where the others average a tenth. [ADR 0112 (Landing a patch series)](0112-landing-a-patch-series.md) is five revisions in 18 days, most of them a change to what the command does, which [`writing-a-series.md`](../topics/engineering/writing-a-series.md) already describes.
- **The rules contradict each other at the edge.** [The README](README.md#weights) says an implementation detail inside an established pattern is not a decision, while [compacting](README.md#compacting-accepted-records) forbids removing a record, so a record that turned out to be a convention has no way out. Two `working` lineages hold a leaning and an undecided question, not a chosen solution.
- **A directory slug is a poor name.** 29 of the 106 slugs differ from their title by more than stop words; `short:` is the name a link already carries.
- **A record keeps its history through a rename.** `git log --follow` followed ADRs 0037, 0104 and 0123 from a flat file back through the revision file it replaced.
- **Full is heavy for a small decision.** 17 `weight: full` records have a Decision under 100 words.
- **A rule that holds of the tree ran on a change.** The grouping check judged only the project docs a change adds, so four docs that predated it declared neither field and a later edit could remove the field from any other unseen. Reading every project doc for it takes milliseconds, and every always-run hook takes under five seconds.

## Decision

Everything in revisions 0 to 9 stands except where this revision says otherwise.

**A lineage is one flat file.** `docs/decisions/NNNN-slug.md`, with no directory per lineage. The slug is taken from `short:` when the lineage is created and never renamed; no check compares it with the title. The number is the identity, is never reused, and is never changed. The two templates move to `docs/decisions/templates/` so the directory holds only records. `revision:` is the current generation, `solution:` is the current answer, and `status:` is the state of the file's text. `supersedes:` and `superseded_by:` go, and `former_ids:` stays. The heading is `# NNNN. <title>`.

**The text is the current revision only.** A file keeps no section of a replaced solution and has no `## Revision notes`. `## Alternatives considered` keeps every option that lost in any revision once, with the reason it lost; a solution the lineage replaced is one of them.

**A `## Revision log` table is the file's last section.** One row per revision, newest first, with the columns `Rev`, `Accepted`, `What changed` and `Why`. A cell is one sentence; a change that needs more is a decision of its own or belongs in the commit message. The first row says what the first solution was. The generated History view is built from the rows, and the old text is in git.

**A material change to an accepted file is a new revision.** Problem, Decision, Invariants, Non-goals and Reconsideration triggers change only in the change that raises `revision:` by one and adds that revision's row. A check compares the file with the base branch, as `check_accepted_records.py` does now. `Editorial-Fix:` and the rest of [Editing a revision](README.md#editing-a-record) apply as before to a file in any state. This holds for both weights; a light file has fewer sections, not a looser rule.

**A pending revision is a full copy beside the file.** `NNNN-slug.next.md` has the same frontmatter with `revision:` one higher and `status:` `working` or `approved`, and is the full text the file will become, so the difference between the two files is the review. A lineage has at most one. The same template checks run on it: an `approved` copy has no open assumptions. An editorial fix to the accepted file is made in the copy in the same change. When the copy is set `accepted`, one change replaces the file with the copy, fills in `Accepted` and the log row, and deletes the copy; nothing is cut and no file is moved. A copy no longer pursued is deleted, and an option worth keeping is added to the file's Alternatives. A lineage with no accepted text yet is one file edited in place with no copy, and an abandoned first draft is deleted unless its rejected reasoning is worth keeping, which keeps `status: abandoned`. There is no maximum age for a copy: the maintainer is the one reviewer and a proposal takes as long as it takes.

**States.** A full record is `working`, `approved`, `accepted`, `abandoned` or `retired`; `superseded` goes. A light record is `working`, `accepted` or `retired`. A lineage has its one accepted file and at most one copy, so "one accepted per lineage" needs no check.

**A project pins the lineage.** `decision:` and `also_implements:` name `ADR-NNNN`, and `ADR-NNNN/next` while the project builds on the pending copy; the `/N` suffix goes. The start gates of revision 5 apply to the file or copy the pin names. The change that accepts a copy rewrites its pins to `ADR-NNNN`.

**A link names the lineage file.** No link or citation names a revision, so the form "ADR 0020 revision 1" ends. The migration points every link to a superseded revision at the current file. A reader who needs the text of an earlier revision reads git history, which the log row says. [`nist-800-53-alignment.md`](../topics/security/policy/nist-800-53-alignment.md) is re-checked when `revision:` of a lineage it references rises, as it was when one became `superseded`.

**A decision holds why, and a topic doc holds how.** A decision states the problem, the choice, the boundary, its invariants, the options that lost and what would reopen it. A command's flags, its stages and their order, a file's fields and a check's list of rules are in the topic doc the decision links, and the decision does not restate them. The test: if renaming a flag or reordering a step would force a revision, the decision is holding specification. No check counts words. A reader reviews a Decision of more than about 500 words for it.

**Weight is the only axis.** There is no `type:` or `class:` field beside `weight:`, and no `tool` weight. `full` is for a decision that touches a trust boundary, a credential, a path that can lose data or block recovery, or takes more than one pull request to reverse, and `light` is anything smaller that is still worth a record, as [Weights](README.md#weights) says. `topic:` groups records for readers. What a record is about does not change its template or its lifecycle.

**A record that is not a decision leaves the set.** A record that turns out to be a convention or an implementation detail has what is worth keeping moved to the conventions or the topic doc that fits, its file deleted, and its number retired so the retired-number check fails a reference to it. A record that holds a leaning or an open question, not a chosen solution, becomes an [exploration](../explorations/README.md), and the references to it are reworded, since nothing durable links to an exploration. Git keeps the text. This replaces "a record is never removed" of [compacting](README.md#compacting-accepted-records); it never merges one record into another, which stays retired.

**A check runs where its fault can appear.** A rule that holds of the tree whatever changed it, such as where a project belongs, runs on the whole tree. A rule that compares a change with its base, or that judges a transition, runs on the change. A rule that only files of one kind can break may be filtered to them. [`doc-checks.md`](../topics/documentation/doc-checks.md#where-a-check-runs) holds the table; a check is not moved to the change to save time. Where a project belongs, the grouping rule of revision 8, is judged on every project doc in the tree, so an edit that removes the field, or that couples a standalone project, fails as a new doc does.

**The existing records convert in one migration.** Every lineage moves to this form together, and the records that are not decisions leave the set in it, so no record is left half converted. Which records leave or change weight, and how the work is cut, belong to the project that carries it ([a plan is a project's](../projects/README.md), never a decision's).

## Alternatives considered

- **Keep the directories and add only the content rule.** Cheapest, and the rule is kept here. It leaves 82 one-file directories, 33 replaced copies and the links to them, and a full lineage structure for the 76% that never have a second revision.
- **A directory per record holding `index.md` and `next.md`.** It gives the copy a place, and 82 of 106 directories would hold one file.
- **File names that are the number alone.** A listing and a search result are numbers, and the slug costs nothing since `short:` exists.
- **Folders by topic.** A topic is a reading aid, nine values apply to a lineage that may change, and a move would rename the file.
- **The pending revision as a section in the accepted file.** One document would hold two states, the template checks could not run on the section, and the review would be the section, not the difference of two whole texts.
- **A `type:` or `class:` field beside `weight:`.** Boundary, platform, convention, tool and process records differ in what they must hold, which weight already sets, and in nothing else. A field no check reads drifts, as `related:` did in revision 8.
- **A `tool` weight.** The same reason, and it mixes the subject of a record with how much it must carry.
- **A separate log file per lineage.** Two files to keep in step, which is the cost this revision removes.
- **Keeping superseded revisions as files.** The reasoning of a replaced solution is in the successor's Alternatives and the text is in git, so the files keep less than either.
- **Converting only light records first.** There are 8 light revisions, too few to show a problem, and the tooling would read two forms for as long as the pilot ran.
- **A maximum age for a pending copy.** Three of the five open overlaps are more than two months old and were not a fault; a single maintainer finishes proposals at the pace of the work.
- **Letting a light file change without a revision.** Two rules for one tree, and the History view would miss its changes.
- **Judging only added project docs, as revision 8 did.** It saved nothing measurable and missed an edit that removes a field or couples a standalone project, and its reason, not failing docs that predated the rule, ended when the last one was placed.
- **Moving every check in one pass.** The audit of the hooks and the project and record checks found only the grouping rule misplaced, so the rule is stated and a check is placed by it when it is written.
- **Narrowing the always-run hooks to a `files:` filter.** Each guards a fault that can be in a file a change did not touch, and each takes about a second or less.

## Consequences

- A lineage with a pending revision is two files, and an editorial fix to the accepted one is made twice. The accepted file stays as built until the copy is accepted, so a reader of a record being revised is never shown the unaccepted text by default.
- A log row for a revision that has no `## Revision notes` has its reason written from the successor's text; one the text does not support says the reason is not recorded.
- A reader who wants the text of a replaced revision reads git, and the log says which change to look at.
- A deleted record leaves a gap in the numbers, and the retired-number list grows by it.
- A project doc that loses its `super_project:` or `standalone:` field, or a standalone one that gains a `depends_on` or a shared lineage, fails the change that does it, whatever that change is about.
- Every change to a Decision is a log row, so a record that is revised often has a long log. The row is one sentence a cell, which keeps the log shorter than the revisions it replaces.
- A decision that records why and links a topic doc for how is shorter, and a change to a command is a change to its topic doc.
- Records that left the set are no longer shown as decisions in the index. What was worth keeping is in the conventions, a topic doc or an exploration.

## Invariants

- No check reads a project's stage count, its place in a `depends_on` chain, a stage's prose or the number of active projects.
- The start gates of revision 5 hold: no project builds on a decision that is not `approved` or on a plan that is a draft, and a project's scope changes after building starts only by a widening pull request that merges first, or at close.
- A new case of a question an existing lineage answers is a revision of that lineage unless that lineage would stand unchanged.
- The grouping check judges every project doc in the tree.
- A rule of the tree is not placed on the change to save time, and a rule that needs the base is not placed on the tree.
- A lineage's cites and cited-by come from its text, never from frontmatter, and no helper or hook fails a lineage for the siblings it lists.
- A lineage is one file, plus at most one `.next.md` copy.
- A number is never reused or changed, including after its file is deleted.
- Problem, Decision, Invariants, Non-goals and Reconsideration triggers of an accepted file change only with a `revision:` bump and its log row, or an `Editorial-Fix:` trailer.
- A log row exists for every `revision:` from 0 to the file's own.
- A decision does not restate behaviour that a topic doc owns.
- No field records a kind of decision beside `weight:`.

## Non-goals

- A check that fails or warns on a project's size or on how many projects are active. Size is a review.
- A priority for projects. [ADR 0082 (Choosing the next project)](0082-choosing-the-next-project.md) stands.
- Requiring a lineage to cite its nearest sibling.
- A way to find a sibling that shares no words with the draft.
- Merging one record into another.
- Changing `relies_on:`, which [ADR 0080 (Reliance on working decisions)](0080-reliance-on-working-decisions.md) owns.
- A check on the length of a Decision.
- Judging which other records are conventions, beyond the ones the migration's project names.
- A limit on how long a pending revision may stay open.

## Reconsideration triggers

- A project is merged or split after it has built, for a reason a size rule would have shown at its start.
- More projects are active than the maintainer can review, with work left unfinished while new work starts.
- A project is tied to another by a signal but belongs to neither of their initiatives, which adds an excuse the check can read.
- Ten lineages are added and none cites a sibling the helper listed, which removes the helper.
- A reader looks for a connection that no text states and cannot find it, which restores a declared field.
- Records written after this revision still open a new lineage for a case of a question a cited sibling answers, which adds the read-only reviewer to the step.
- A merge turns out to be needed that a check at creation could not have shown.
- A new revision per case makes a lineage's Decision too long to read.
- A pending copy drifts from its accepted file, and a wrong text is accepted because the copy was not rebased.
- A reader needs the text of a replaced revision often enough that the log and git are not enough.
- Tool records still need revisions that a topic doc could have taken, after the content rule.
- A lineage needs two pending revisions at once.
- A whole-tree check grows slow enough that the time of a run is a reason to place it by file or by change.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 10 | 2026-12-21 | Judges where a project belongs on every project doc in the tree, and places a check by where its fault can appear. | The grouping check judged only added docs, so four docs went unplaced and an edit could remove a field unseen, and no rule said where a check belongs. |
| 9 | 2026-12-19 | Stores a decision as one file with a revision log and a pending copy, and removes the records that are not decisions. | Most lineages have one revision and a superseded revision kept less of an old solution than git does. |
| 8 | 2026-12-08 | Has a project declare its initiative when it is added, lists a draft's same-topic siblings, and drops narrows and related. | The initiative label was added afterwards and its absence meant both standing alone and never considered, and no step asked when a project was added. |
| 7 | 2026-12-07 | Leaves the size of a project and the number of active projects to the maintainer's judgement when a plan is confirmed. | The three warnings never failed and no commit was found to act on them. |
| 6 | 2026-12-06 | Keeps accepted records whole and makes a new case of an existing question a new revision, so records are no longer merged or demoted. | Merging accepted records wrote eight lineages from 17 numbers, each folded record written while an earlier one on the same question stood, and the checklist did not ask whether the sibling it cited was the same question. |
| 5 | 2026-11-13 | Requires a confirmed plan and a fixed scope before building, sizes a project to close alone, and cuts a superseded record to what it decided. | A plan drawn up while its decision was working went stale unseen, its scope was guessed early and widened late, and the de-risking stage was tracked twice. |
| 4 | 2026-11-07 | Moves open questions to explorations, adds two decision weights and requires an approved decision before a project starts. | Unsettled questions, small decisions and accepted records that had grown long had no home or way to be kept small. |
| 3 | 2026-10-20 | Lets a project doc be deleted when each revision it names is accepted or still named by a remaining project. | A project that carried a second decision in also_implements could not survive a merge, and one could be deleted with that decision unaccepted and unnamed. |
| 2 | 2026-09-24 | Lets several projects implement one decision, with the last one to close accepting it. | One threat model was built by three projects, and the first to finish could not meet the closing checklist while the others still named its decision. |
| 1 | 2026-09-22 | Adds also_implements as a validated, non-gating field, and a generated view of open decisions no project covers. | An audit found open decisions with no project, and a project that completes another decision was said only in prose a script could not read. |
| 0 | 2026-09-22 | The first solution. | |
