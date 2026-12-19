# Architecture Decision Records

A decision record explains *why* the system is built the way it is, when
the reasoning isn't obvious from the code. It is not a changelog, a bug
log, a plan, or a description of current behavior — those live in git
history, [`projects/`](../projects/README.md), and topic docs
([`docs/README.md`](../README.md)).

Write one when a decision:

- trades off two real options and the choice isn't obvious from the code
  alone (e.g. accepting a security gap because the alternative isn't
  available on a given platform)
- would be expensive to reverse, or someone new would otherwise have to
  reconstruct it from old commits

Skip it for a trivial or cheaply reversible choice, an implementation
detail inside an established pattern, or a temporary experiment. A
question with no chosen solution yet is an
[exploration](../explorations/README.md), not a decision; a `working`
revision is a chosen solution that still has open assumptions.

## Weights

A revision carries `weight: full` (the default) or `weight: light`.

- **Full** when the decision touches a trust boundary, a credential, a path
  that can lose data or block recovery, or would take more than one pull
  request to reverse. Use [`TEMPLATE.md`](TEMPLATE.md).
- **Light** for anything smaller that is still worth a record: a problem,
  the context that decides it, the decision, the option that lost, and what
  would reopen it, using [`TEMPLATE-light.md`](TEMPLATE-light.md). It has no
  Invariants, Non-goals or Validation, and its body stays under the length
  `doc_graph.py` sets; `check_doc_drift.py` fails one that has a forbidden
  section or runs over.
- A choice that would not surprise a reader of the code is not a decision at
  all. It goes in a topic doc or the conventions.

Lineages, states, supersession and editing work the same for both weights.
A light record that turns out to need invariants becomes a new, full
revision. The generated decision index marks a light one.

## Single-file records

[ADR 0037 revision 9 (Decision and project workflow)](0037-decision-and-project-documentation-workflow/revision-009.md) stores a decision as one file. Until
every lineage has converted, the directory form of the sections below still holds for the lineages that keep it, and a lineage is read in either form.

- **One file.** `NNNN-slug.md`, the slug taken from `short:` when the file is created and never renamed. The number is the identity and is never reused.
  `revision:` is the current generation, `solution:` the current answer and `status:` the state of the file's text. There is no `supersedes:`, no
  `superseded_by:` and no `superseded` state: the log keeps what a revision replaced. The heading is `# NNNN. <title>`.
- **Current text only.** A file keeps nothing of a solution it replaced. `## Alternatives considered` keeps every option that lost in any revision, once,
  with the reason it lost.
- **A revision log.** `## Revision log` is the file's last section: a table with the columns `Rev`, `Accepted`, `What changed` and `Why`, one row per
  revision, newest first, one sentence a cell. The first row says what the first solution was. Every row but the file's own has a date, and the file's own
  has one once it is `accepted`. A change that needs more than a sentence a cell is a decision of its own, or belongs in the commit message. The generated
  History view is built from the rows, and the old text is in git.
- **A material change is a new revision.** Problem, Decision, Invariants, Non-goals and Reconsideration triggers of an `accepted` file change only in the
  change that raises `revision:` by one and adds that revision's row. [`check_accepted_records.py`](../../tools/doc_scripts/check_accepted_records.py)
  compares the file with the base branch. The `Editorial-Fix:` trailer and [Editing a revision](#editing-a-revision) apply as before. Both weights follow it.
- **A pending revision is a full copy.** `NNNN-slug.next.md` has the same frontmatter with `revision:` one higher and `status:` `working` or `approved`,
  and is the whole text the file will become, so the difference between the two files is the review. A lineage has at most one, and the copy's log rows
  below its own match the file's. The same template checks run on it: an `approved` copy has no open assumptions. An editorial fix to the file is made in the
  copy too. Accepting the copy is one change: it replaces the file's text, fills in `Accepted` and its row, and deletes the copy. A copy no longer pursued is
  deleted, and an option worth keeping goes to the file's Alternatives. A lineage with no accepted text yet is one file edited in place. There is no
  maximum age for a copy.
- **States.** A full record is `working`, `approved`, `accepted`, `abandoned` or `retired`. A light record is `working`, `accepted` or `retired`.
- **Pins.** A project's `decision:` and `also_implements:` name `ADR-NNNN`, or `ADR-NNNN/next` while the project builds on the pending copy. The change that
  accepts a copy rewrites its pins to `ADR-NNNN`.
- **Links.** A link names the lineage's file. No link or citation names a revision. [`nist-800-53-alignment.md`](../topics/security/policy/nist-800-53-alignment.md)
  records the revision of each linked ADR it was reviewed against under `Reviewed at`, and the drift check fails when a revision has risen past its row.
- **Why, not how.** A decision states the problem, the choice, the boundary, its invariants, the options that lost and what would reopen it. A command's
  flags, its stages and their order, a file's fields and a check's list of rules are in the topic doc the decision links, and the decision does not restate
  them. If renaming a flag or reordering a step would force a revision, the decision is holding specification. A Decision of more than about 500 words is
  read for it.
- **One axis.** `weight:` is the only one: no `type:`, no `class:`. `full` is for a decision that touches a trust boundary, a credential, a path that can lose
  data or block recovery, or takes more than one pull request to reverse, and `light` is anything smaller that is still worth a record.
- **A record that is not a decision leaves the set.** A convention or an implementation detail has what is worth keeping moved to the conventions or the topic
  doc that fits, and its file is deleted. A leaning or an open question becomes an [exploration](../explorations/README.md). The number is listed in
  [`retired-numbers.md`](retired-numbers.md) with what became of it, and the retired-number check fails a reference to it. Git keeps the text.
- **Templates.** [`TEMPLATE-single-file.md`](TEMPLATE-single-file.md) and [`TEMPLATE-single-file-light.md`](TEMPLATE-single-file-light.md).

## Lineages and revisions

One **lineage** per problem: a directory `NNNN-problem-slug/` holding one
file per solution tried for it. The lineage's number identifies the
problem and is never reused. The title names the problem, never the
solution ("Secret storage", not "OpenBao, not a file cache"); each
revision's `solution:` field carries the answer. Use
[`TEMPLATE.md`](TEMPLATE.md).

Files are `revision-NNN.md`, numbered by **generation**: `revision-000.md`
is the original solution and `revision-001.md` is what replaces it.
Competing solutions are weighed in an [exploration](../explorations/README.md)
until one is chosen, so a lineage has no lettered candidates. A revision is
named in `supersedes`, `superseded_by`, and a project's `decision:` by its
number.

Revision 0 opens with `# NNNN. <title>`, the lineage's
number and its `title:`; a later revision opens with a
heading that names its own solution. No revision repeats its state as a
`**Status:**` line in the body: `status:` in the frontmatter is the only
record. `check_doc_drift.py` fails both.

Before creating a lineage, check that:

1. the problem can be stated without naming a solution;
2. a different solution could later answer the same problem;
3. replacing the solution would replace the whole record. If part of it
   would still stand, that part is a second problem — make two lineages;
4. no existing lineage already answers the question. Run
   [`suggest_adr_siblings`](../topics/documentation/project-checks.md#sibling-suggestions)
   on the draft, which lists the lineages of its topic that share the most words
   with it. Name the nearest lineage the record cites or would cite, and say why the new case is not
   that lineage's problem. A new case of a question an existing lineage
   answers is a new revision of it, which carries every Decision point,
   Invariant, Non-goal and trigger of the revision it supersedes and adds the
   case; a revision may widen what a lineage decides as well as replace its
   solution. A new lineage opens only where the existing one would stand
   unchanged.

A lineage is not a topic grouping. Several decisions that make up one
initiative are separate lineages sharing a `topic:`; the generated
[decision index](https://wenenhoe.github.io/homelab/decision-index/#by-topic) groups by it.

## Revision states

| State | Meaning | Reasoning may change? |
| :--- | :--- | :--- |
| `working` | A solution under consideration; open assumptions allowed. | Yes |
| `approved` | No open assumptions; production implementation may begin. | Yes, but a new material assumption returns it to `working`. |
| `accepted` | Implemented and on `main`. | No — editorial fixes only. |
| `superseded` | Replaced by a later revision that is itself `accepted`. It keeps only its frozen sections. | No |
| `abandoned` | A `working` revision no longer pursued. Keep it if the rejected reasoning is useful; delete it if it was only exploration. | No |
| `retired` | The problem no longer exists and nothing replaces the solution. | No |

```text
working ─────► approved ─────► accepted ─────► superseded
   │  ▲            │                │       (a successor is accepted)
   │  └────────────┘                └─────► retired
   │   new material assumption
   └─────► abandoned
```

`accepted` means what most ADR practice means by it — binding and
immutable. `approved` is the state before that: authorized to build, not
yet built.

- Only one revision per lineage is `accepted`. A successor can be
  `working` beside an `approved` or `accepted` revision, or `approved`
  beside an `accepted` one; the older revision becomes
  `superseded` only once the successor is `accepted`, and the successor
  declares `supersedes:` back. The change that makes the older revision
  `superseded` also cuts it to the sections listed under
  [Superseded revisions](#superseded-revisions).
- A material change to an `accepted` or `superseded` revision is a new
  revision in the same lineage, never an edit. When a superseded ADR is
  referenced from [`nist-800-53-alignment.md`](../topics/security/policy/nist-800-53-alignment.md),
  re-check the mapping in the same patch; `check_doc_drift.py` fails
  until it is addressed.
- At most one revision of a lineage is `approved`, since approval
  authorizes one design to be built, never two. Replacing an `approved`
  revision is an in-place edit of it ([Editing a
  revision](#editing-a-revision)), not a new one: the new design stays
  `working` as a successor until the older revision is `accepted`, or is
  folded into the older one, whose number it keeps. Folding writes the
  successor's content into the older revision, deletes the successor, and
  points every `decision:`, `also_implements:` and link at the older
  revision. `check_doc_drift.py` fails a lineage with two.
- A generation has one revision. Competing solutions are weighed in an
  [exploration](../explorations/README.md) and the chosen one is written as
  the revision, with the others in its Alternatives.

### Relying on another lineage

A revision whose reasoning holds only while another lineage's boundary does
says so with `relies_on:`, a list of entries each naming the lineage (`adr`)
and the boundary or invariant presupposed (`reason`), in the shape of a
project's `depends_on:`. It is not a link in the text, which connects without
depending, and a lineage never relies on itself. Adding it to an `accepted`
revision is a metadata change. The docs check reads declared reliance only,
never links in prose, and warns about one whose target is not
settled yet; see
[`doc-checks.md`](../topics/documentation/doc-checks.md#docs-drift-check).

## Assumptions

An **assumption** is an explicitly identified condition that must be true
for the solution to be valid. Only open ones are recorded, under
`## Assumptions`; resolving one folds the fact into Context (or changes
the Decision) and deletes the entry. A revision with any entry can't be
`approved` — `check_doc_drift.py` enforces it — and no project builds on it
meanwhile: a project that names it is a draft plan.

Unknown unknowns are not predicted. When implementation finds a
condition that invalidates the solution, record it as an assumption and
return the revision to `working`; the project stops (see
[`docs/projects/README.md#stop-conditions`](../projects/README.md#stop-conditions)).
An agent implementing a project may do exactly that — append an open
assumption and set `approved` → `working` — and nothing else to its
`approved` or `accepted` revision, except condensing it in the change that sets
it `accepted` ([Editing a revision](#editing-a-revision)), adding a diagram or table under
[Diagrams and tables](#diagrams-and-tables) and adding or correcting a
short name in a link's text under [Citing a decision](#citing-a-decision).

What holds that limit differs by state. In an `accepted` revision a frozen
part is held by `check_accepted_records.py`
([Compacting accepted records](#compacting-accepted-records)), and any other
change outside the allowance is the maintainer's to read before delivery.
In an `approved` revision a material edit in place is allowed
([Editing a revision](#editing-a-revision)) and no script limits who makes it, so for an agent not implementing the project it is the
maintainer's reading of the series.

## Editing a revision

- **Editorial** (typos, a wrong fact that was wrong at the time, a link,
  or a diagram or table that adds no claim — see
  [Diagrams and tables](#diagrams-and-tables)) — any state.
- **Condensing** (removing narration, history, or text another doc
  already holds, without changing what was decided or why) — editorial
  in a `superseded` or `abandoned` revision, since it is a record of what
  was tried and no reasoning is left to protect. In an `approved`
  revision it is part of the change that sets it `accepted`, made by whoever
  makes that change, since the revision is frozen afterwards
  ([Compacting accepted records](#compacting-accepted-records)). In an
  `accepted` revision it is the maintainer's compaction; any other edit of
  that kind is material.
- **A moved file** (a note after a file's first mention in the revision
  that it was renamed or removed: `old (renamed: new)`, `old (removed)`
  or `old (removed; replaced by: new)`) — editorial in any state,
  `accepted` included. It only inserts: the sentence keeps the old name,
  which is what was true when it was written, and the note adds where
  the file went. A table row pairing the old name with the new one needs
  none.
- **Metadata** (`status`, `supersedes`, `superseded_by`,
  `former_ids`, `relies_on`) — any state; it records lifecycle, not
  reasoning.
- **Material** (the solution, its rationale, its validity conditions) —
  in place while `working` or `approved`; a new revision once `accepted`.

If it is unclear which side a change falls on, treat it as material.

## Diagrams and tables

A revision may carry a Mermaid diagram or a table where structure reads
better than prose: who promotes into what, the order of a handoff, which
identity may reach what. One that only restates what the revision already
says is an editorial change, so it may be added to a revision in any
state, `accepted` and `superseded` included.

- **It adds no claim.** It shows the Decision's mechanism and says
  nothing the prose doesn't. Where the two disagree the prose is the
  record and the visual is the one to fix. A visual that can't be drawn
  without a new claim needs that claim in the prose first, which in an
  `accepted` revision means a new revision.
- **It says what it is.** One sentence before it states that it shows the
  design as this revision decided it, not what runs now. What runs now is
  in the topic docs and [`architecture/`](../architecture/README.md).
- **It fits the content.** A `flowchart` for paths, promotion and
  triggers; a `sequenceDiagram` for a handoff in order; a table for facts
  that enumerate, such as a from-to move or identities against what each
  may reach. Not in `## Alternatives considered`: each option's reason is
  a sentence, which a table cell would turn into a paragraph.
- **It is written by hand, in text.** Plain Mermaid in a fenced block, or
  a markdown table — no images, which don't diff, and no generated
  diagrams, for the reasons in
  [`architecture/README.md`](../architecture/README.md).
- **It renders.** The `mermaid-check` job renders every diagram on a pull
  request that changes markdown, and `python3 -m doc_scripts.check_mermaid`
  from `tools/` does the same by hand with Docker
  ([Mermaid render check](../topics/documentation/doc-checks.md#mermaid-render-check)).
  It fails a diagram that does not render; it says nothing of layout or of
  the Mermaid version GitHub draws with, so look at a new or changed diagram
  rendered too. Write a numbered edge label as `1 .`, not `1.`: a label that
  starts with `1.` is parsed as a markdown list and renders as an error.

## Citing a decision

Link a lineage by its number and short name, so a reader sees what it is
about without following the link:
[ADR 0044 (CD agent trigger)](0044-prod-automation-trigger-and-execution/revision-000.md).
Put a revision after the number when it matters:
[ADR 0020 revision 1 (Automation identity scope)](0020-automation-identity-and-access-scope/revision-001.md).
The name is the lineage's `short:` field, which is the same in every
revision and unique across lineages, and `check_doc_drift.py` fails a link
that carries a different one. Renaming it is an editorial change in any
state, made with the links that carry the old name. A link with only the
number still passes: the name is for the reader. Adding or correcting the
name in a link's text is editorial, so an agent may do it in an `approved`
or `accepted` revision.

The link is also the connection: the decision index and each decision page
show the lineages a lineage's current revision links and the lineages whose
current revision links it, and no field records a connection that no text
states.

## Superseded revisions

What is current in a lineage is in its `accepted` revision, so a `superseded`
one keeps only what it decided: its Problem, Decision, Invariants, Non-goals
and Reconsideration triggers sections, as written, with its frontmatter and
title heading. Context, Alternatives considered, Consequences, Validation,
Revision notes and any other section go. The options that lost belong to the
successor's Alternatives, not here.

This is not one of the compacting operations below: it is part of
superseding, made in the same change by whoever sets the successor `accepted`,
agent or maintainer. `check_doc_drift.py` fails a `superseded` revision that
keeps another section, and `uv run python -m doc_scripts.check_doc_drift --fix`
from `tools/` cuts it. The frozen sections cannot change, so the cut cannot alter
what was decided.

## Compacting accepted records

An `accepted` revision cannot be edited, but it may be shortened in place if
what it decided is unchanged. The change that sets a revision `accepted`
condenses it first, whoever makes that change, while the revision is still
`approved` and can be edited in place. Condensing one that is already `accepted`
is the maintainer's, and a pull request that does it says so. A record is never
merged into another and never removed: a change to what it decided is a new
revision, and a record that was only an implementation detail is not written as
a decision ([Weights](#weights)).
[`suggest_adr_consolidation.py`](../../tools/doc_scripts/suggest_adr_consolidation.py)
lists accepted records that read like implementation detail and changes
nothing, and with `--report` also says where the approved revisions no project names are listed.

- **Condense.** Shorten an `accepted` revision in place if
  what it decided is unchanged. Its title, its one-line `solution`, and its
  Problem, Decision, Invariants, Non-goals and Reconsideration triggers
  sections are frozen; Context narration, Consequences and Validation may be
  cut. [`check_accepted_records.py`](../../tools/doc_scripts/check_accepted_records.py)
  compares those parts with the base branch and fails a pull request that
  changes one. A link target, a moved-file note or a short name in a link's
  text is not a change. A typo or a fact that was wrong at the time inside a
  frozen section is an editorial fix: a commit of the pull request carries an
  `Editorial-Fix: <path>` trailer naming the file.

Nothing is renumbered: a number identifies a problem for good, and an
accepted record stays in the tree. A record that is merely an implementation
detail is not a decision: [Weights](#weights) says where such a choice goes.

## Projects

An `approved` revision is what a [project](../projects/README.md)
implements, linked by the project's `decision:` field. Several projects
may implement one revision; it becomes `accepted` in the pull request that
closes the last of them, and the resulting behavior is described in topic
docs. See
[`docs/projects/README.md#when-a-project-finishes`](../projects/README.md#when-a-project-finishes).

## Finding a decision

The generated [decision index](https://wenenhoe.github.io/homelab/decision-index/) lists every lineage by
[number](https://wenenhoe.github.io/homelab/decision-index/#by-number) and by
[topic](https://wenenhoe.github.io/homelab/decision-index/#by-topic), the
[open decisions](https://wenenhoe.github.io/homelab/decision-index/#open-decisions) with the projects that
implement them, and the [history](https://wenenhoe.github.io/homelab/decision-index/#history) of superseded
and abandoned revisions.

A number that left the set is listed in [`retired-numbers.md`](retired-numbers.md).
