---
id: ADR-0037
revision: 8
type: adr
title: "Recording decisions, tracking execution, and keeping docs true"
short: Decision and project workflow
solution: "A project declares its initiative or why it has none when it is added, a helper lists a draft lineage's same-topic siblings, and the relations between lineages come from the text, with `narrows` and `related` removed"
summary: "How a new project is placed in an initiative, how a new lineage finds its siblings, and how decisions are shown to be connected."
topic: documentation-process
status: accepted
---

# 0037. Recording decisions, tracking execution, and keeping docs true

## Context

An initiative is a `super_project:` label on a project, with one line in the [Initiatives](../projects/README.md#initiatives) list. The label is added afterwards, once projects turn out to be coupled, and an absent label means both "stands alone" and "never considered". Four of the 28 projects have none today, and no step asks the question when a project is added. A decision has the opposite: [the checklist before a lineage](README.md#records) asks for the nearest sibling and why the new case is not its problem, but that is prose, and nothing lists the candidates.

Four facts bear on how to place each rule:

- **Lineages are few per topic.** `topic:` is a required field with nine values, and the 104 lineages in `working`, `approved` or `accepted` revisions hold between 5 and 25 each. A same-topic list is short enough to read, so no new attribute is needed to narrow the comparison.
- **The only reviewer checklist tried on decision records missed its bar.** It judged edits to `approved` and `accepted` revisions, not siblings, and 5 of 16 judged findings were valid, under the half [the review page](../topics/engineering/agent-review.md) requires, so it was removed. Ranking candidates by shared words is something a script decides; whether one is a sibling is a person's call.
- **`narrows` has no case left.** It was added so that a later lineage could replace part of an accepted record without editing it. Revision 6 made a new case of a question an existing lineage answers a revision of that lineage, and a lineage that would stand unchanged is not narrowed. What remains is the "Narrowed by" note in the generated index and a check that its target exists; no check treats any part of the older record as void, so a reader cannot tell which part. The eight uses read as sub-problems of a large lineage, for example a pass rule for DNS beside the gateway record, or the title of a layer's pull request beside series delivery. The older record stays in force in each.
- **`related:` is hand-kept and often not true.** Of its 315 entries on the live lineages, 77 (24%) name a lineage the record's own text never mentions, 140 (44%) only repeat the topic the index already groups by, and 75 (24%) are listed back by the target, while the index prints each entry on both lineages. A few lineages are listed by many (one by 18), which reads as a habit more than a connection. The index has no other view of which lineages cite which, so the field is the only way a reader finds neighbours. The records already link the lineages they cite by number and short name, and `check_doc_drift.py` already resolves and checks those links. A dependence is not a connection: [ADR 0080 (Reliance on working decisions)](0080-reliance-on-working-decisions.md) declares it with `relies_on:`, which stays.

[What a check must earn](../topics/engineering/conventions.md#what-a-check-must-earn) removes a warning that never fails, as revision 7 did, so neither new rule is a warning.

## Decision

Everything in revisions 0 to 7 stands except where this revision says otherwise.

**A project says where it belongs when it is added.** Every project doc declares exactly one of `super_project: <name>` and `standalone: <reason>`, a one-line reason. The check that runs when a project doc is added fails a doc that declares neither or both, and a doc that declares `standalone:` while a coupling signal ties it to another project. The signals are those the doc already carries:

- a `depends_on` entry between the added project and another, in either direction;
- the same `decision:` or `also_implements:` lineage as another project.

The failure names the project and the signal and gives the two ways out. The project joins the initiative of the project it is coupled with. Or, when that project has no initiative, the same change gives both a `super_project:` and adds the initiative to the Initiatives list with what it delivers, which the generator already requires. A topic shared with other projects is not a signal.

The check reads only the project docs a change adds, as the start gates do. A project doc already in the tree that declares neither is not failed. The four that have no initiative today are decided once by the maintainer, outside the check. The generated views group `standalone:` projects as they group the unlabelled ones now, with the reason beside each.

**The links between lineages come from the text.** For each lineage the generator builds the lineages it cites and the lineages that cite it, from the links in the current revision of every lineage, and the decision index and each decision page show both. A link to any revision of a lineage counts for the lineage. `related:` is removed: the field, its validation, the template lines and the "Related" note in the index. A `related:` in a revision fails as a field that no longer exists, as `track` and `phase` do. A connection that no text states is no longer recorded; stating it in an `accepted` record would be a new revision.

**`narrows` is removed** in the same way: the field, its validation, the "Narrowed by" note, the template line and the README section on partial supersession go, along with the checks that a lineage does not narrow itself and that its target exists. The eight revisions that carry it lose the entry. Where the narrowing lineage's reasoning holds only while the older boundary does, and the older lineage has an `accepted` revision, it carries a `relies_on:` entry with its reason. Otherwise the citation in its text is the connection the generated view shows. Editing that metadata on an `accepted` revision is editorial.

**A draft lineage is shown its siblings.** A helper takes a draft revision 0, reads the lineages of its `topic:`, ranks them by the words their `short`, `summary` and Problem share with the draft, and prints the top few that the draft does not already cite, each with its summary. It prints and changes nothing, runs in no hook and no CI job, and is named in item 4 of the checklist before a lineage: run it on the draft, then name the nearest lineage and say why the new case is not its problem. It is on demand, as the existing `suggest_` helpers are, so it is not a warning that never fails.

Merging and demoting accepted records stay retired, as revision 6 decided, and `relies_on:` is unchanged by this revision.

## Alternatives considered

- **A warning when a project is added with no initiative.** A warning that never fails is made to fail or removed, so it would be removed again. Rejected.
- **An initiative for every project.** A one-project initiative exists only to fill the field, which [the projects README](../projects/README.md#hierarchy) already says not to add for naming's sake. Rejected; `standalone:` stays an allowed answer.
- **A trailer that excuses `standalone:` when a signal is present.** A reason a script cannot read would pass the check without anyone judging it. Rejected until a failure shows it is needed; see the triggers.
- **A signal from overlapping `allowed_paths`.** A project is added before it builds, and the field is set when building starts, so it holds nothing when the check runs. Rejected.
- **Taking the initiative from `topic:`.** Topics belong to decisions, there are nine, and an initiative is a few projects. Rejected.
- **A reviewer checklist for siblings.** The one tried on decision records missed its bar, and ranking candidates is deterministic work for a script. The read-only reviewer that revision 6 names stays the next step if records still duplicate. Rejected for now.
- **Keep `related:` and prune the uncited entries.** The entries are hand-kept and one-sided, so the same drift returns. Rejected.
- **Keep `related:` and fail an entry the text does not cite.** It turns the field into "listed and cited", which the text already says, and the 77 entries would have to be fixed first, in records that cannot be edited. Rejected.
- **Require a lineage to cite its nearest sibling and fail without it.** The helper has no record yet of what it finds, so a failing check would be written before its false failures are known. Deferred, not adopted.
- **Keep `narrows` and enforce when it may be used.** Under revision 6 no case is left for it to enforce. Rejected.
- **Merge the eight narrowing lineages into the records they narrow.** That edits the frozen sections of accepted records, which revision 6 retired. Rejected.

## Consequences

- A project's place is stated when it is added, and a project that is coupled to another cannot say it stands alone. A project can still be wrongly grouped, since the check reads signals, not meaning.
- A lineage is added after a list of same-topic candidates the author can read, and still decides alone whether any is a sibling.
- A connection is what the text cites, so it cannot go stale or point one way. An incidental mention counts as a citation, which makes "Cited by" a weaker signal than a hand-picked field was meant to be, but a true one.
- The connections that only `related:` held, and `narrows` notes, are not recorded. The index still groups by topic, and a dependence stays in `relies_on:`.
- A very large lineage that gains a case is revised or given a plain sibling, and no field says it replaced part of the older one. Revision 6's third trigger is where that shows.

## Invariants

- No check reads a project's stage count, its place in a `depends_on` chain, a stage's prose or the number of active projects.
- The start gates of revision 5 hold: no project builds on a decision that is not `approved` or on a plan that is a draft, and a project's scope changes after building starts only by a widening pull request that merges first, or at close.
- A new case of a question an existing lineage answers is a revision of that lineage unless that lineage would stand unchanged.
- The grouping check judges only project docs a change adds.
- A lineage's cites and cited-by come from its text, never from frontmatter, and no helper or hook fails a lineage for the siblings it lists.

## Non-goals

- A check that fails or warns on a project's size or on how many projects are active. Size is a review.
- A priority for projects. ADR 0082 stands.
- Requiring a lineage to cite its nearest sibling.
- A way to find a sibling that shares no words with the draft.
- Merging or demoting accepted records.
- Changing `relies_on:`, which [ADR 0080](0080-reliance-on-working-decisions.md) owns.

## Reconsideration triggers

- A project is merged or split after it has built, for a reason a size rule would have shown at its start.
- More projects are active than the maintainer can review, with work left unfinished while new work starts.
- A project is tied to another by a signal but belongs to neither of their initiatives, which adds an excuse the check can read.
- Ten lineages are added and none cites a sibling the helper listed, which removes the helper.
- A reader looks for a connection that no text states and cannot find it, which restores a declared field.
- Records written after this revision still open a new lineage for a case of a question a cited sibling answers, which adds the read-only reviewer to the step.
- A merge turns out to be needed that a check at creation could not have shown.
- A new revision per case makes a lineage's Decision too long to read.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 8 | 2026-12-08 | Has a project declare its initiative when it is added, lists a draft's same-topic siblings, and drops narrows and related. | The initiative label was added afterwards and its absence meant both standing alone and never considered, and no step asked when a project was added. |
| 7 | 2026-12-07 | Leaves the size of a project and the number of active projects to the maintainer's judgement when a plan is confirmed. | The three warnings never failed and no commit was found to act on them. |
| 6 | 2026-12-06 | Keeps accepted records whole and makes a new case of an existing question a new revision, so records are no longer merged or demoted. | Merging accepted records wrote eight lineages from 17 numbers, each folded record written while an earlier one on the same question stood, and the checklist did not ask whether the sibling it cited was the same question. |
| 5 | 2026-11-13 | Requires a confirmed plan and a fixed scope before building, sizes a project to close alone, and cuts a superseded record to what it decided. | A plan drawn up while its decision was working went stale unseen, its scope was guessed early and widened late, and the de-risking stage was tracked twice. |
| 4 | 2026-11-07 | Moves open questions to explorations, adds two decision weights and requires an approved decision before a project starts. | Unsettled questions, small decisions and accepted records that had grown long had no home or way to be kept small. |
| 3 | 2026-10-20 | Lets a project doc be deleted when each revision it names is accepted or still named by a remaining project. | A project that carried a second decision in also_implements could not survive a merge, and one could be deleted with that decision unaccepted and unnamed. |
| 2 | 2026-09-24 | Lets several projects implement one decision, with the last one to close accepting it. | The reason is not recorded. |
| 1 | 2026-09-22 | Adds also_implements as a validated, non-gating field, and a generated view of open decisions no project covers. | The reason is not recorded. |
| 0 | 2026-09-22 | The first solution. | |
