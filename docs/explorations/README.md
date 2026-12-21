# Explorations

An exploration holds a question that has no chosen solution yet: the facts
that bear on it, the options, and what each would cost. It is where thinking
happens before a decision exists, so a [decision record](../decisions/README.md)
is only written once a choice is made. It is not a plan, a record of what was
decided, or a description of current behavior; those are
[`projects/`](../projects/README.md), [`decisions/`](../decisions/README.md) and
[`topics/`](../topics/README.md).

Open one when a question is worth writing down before it can be answered: two
or more real options, a fact that has to be found first, or a
reconsideration trigger of an accepted decision that has fired. Skip it for a
question one person can answer in a sentence.

## Shape

One file per question, `<slug>.md`, with no number. Use
[`TEMPLATE.md`](TEMPLATE.md). The frontmatter carries `id` (`EXP-` and the
slug), `type: exploration`, `title` (the question, without naming a solution),
`summary`, `topic` (the decision topics), `status: open` and optionally
`related` (decision lineages it bears on). The body holds the question, the
facts that matter, the options with what each would cost, and optionally a
leaning.

## What an exploration may say

Every exploration is opened here; there is no private tier. What decides whether a
question can be one is how it is asked, not where it is filed. An exploration asks for
a capability: its title, facts and options read as a design question and what each
option costs, and say nothing about a weakness, an exposure, a window in which
something is unavailable or unmonitored, a date, or a measured state of a live host
([data classification](../topics/security/policy/data-classification.md#placing-information)).
An open question in a record that already says `Unknown` is public and may be an
exploration.

A question that cannot be asked without stating such a fact is not an exploration, and
neither is one that reads as neutral but, with the public facts beside it, shows a gap
neither shows alone. It is a finding in the private tracker, filed by hand and triaged,
and its reason is the finding's description. The public side gets the work once it can
be described by what it does: an exploration framed by the capability, or an ADR or
project. The finding names that item in its `tracked_in`, and the public item never
names the finding or its reason.

A question about the private tracker's own tools is neither: it concerns no part of this repository and is tracked there.

A session that meets such a question does not open it here. It says in its reply, which
is no file of the repository, that it belongs in the tracker and which question of
[placing information](../topics/security/policy/data-classification.md#placing-information)
made it so, and leaves the filing to the maintainer. When it is unclear whether a
question reads as neutral, it takes the finding.

A public exploration is never changed to reflect a private result: the weakness is
fixed by an ordinary change described by what it does, and the exploration is deleted
when its question ends.

## How one ends

The pull request that ends an exploration deletes it. There is no archive and
no `closed` state: git holds the history, and the options that lost move into
the new record's Alternatives. It ends in one of three ways:

- **A decision is written.** A full or light record, `working` or
  `approved` according to whether assumptions remain. Its Alternatives carry the
  options the exploration weighed.
- **A project is opened** for work that needs no decision.
- **The question is dropped.** The pull request says why in its description.

When a reconsideration trigger of an `accepted` revision fires, open an
exploration; it ends in a new revision of that lineage or is dropped.

## Rules

- **Nothing durable points at an exploration.** It is deleted when it ends, so
  a link from a decision, topic doc, project or comment would dangle.
  `check_doc_drift.py` fails any file outside this directory that names one,
  apart from the generated [planning view](https://wenenhoe.github.io/homelab/project-planning/#open-explorations),
  which lists the open ones. An exploration may link to anything.
- **It stays small.** A question that grows a design is a decision that has
  not been written yet.
- **No dates.** The planning view lists each open exploration by name, with its question, and shows no date or age: for a single maintainer building in public a date is of no use, and git holds when a file changed. Nothing warns about age.
- **No incident detail.** The rule in
  [`docs/README.md#public-repo`](../README.md#public-repo) applies.
