---
id: EXP-fetch-hosts-for-candidates
title: "How should a session read the documentation of a tool that is only a candidate?"
type: exploration
status: open
summary: "Whether the vendor-docs host list should name hosts for tools that appear only in explorations or decisions not yet accepted, and what ties such a host to its record."
topic: repository-tooling
related: [ADR-0122]
---

# How should a session read the documentation of a tool that is only a candidate?

A session reads a vendor's documentation only through the `vendor-docs` subagent, and only from
a host in `.claude/fetch-hosts.json`. A host is on the list when it documents a component of
the lab: an app in the catalog, an Ansible role, or a path of the repository, and the drift
check requires that component to exist. An exploration or an unaccepted decision weighs tools
the lab does not run yet, so the work that most needs a vendor's pages, comparing options on
their documented limits, has no host to read them from. The question is how the list should
treat such a candidate, if at all.

## What bears on it

- **The list is a control.** [ADR 0122 (Where coding-agent work runs)](../decisions/0122-where-coding-agent-work-runs.md)
  makes it the one place that decides what a session can read. Naming a host widens what the
  subagent reads, and the decision to do so is the maintainer's. The drift check warns about an
  app with no host and does not fail, so that a failing run does not produce an entry written to
  satisfy it.
- **What a candidate needs.** A page or two of a vendor's documentation, read once or twice
  while a question is open, and then nothing if the tool is not chosen. A standing entry for it
  outlives the question.
- **What a candidate has in common with a component.** Nothing the check can verify: there is no
  app, role or path for `for:` to name. What exists is the record that names the tool, an
  exploration or a decision that is `working`, and that record is deleted or accepted when its
  question ends.
- **Who may add one.** An entry is a change to the list, so it goes through a pull request the
  maintainer reviews. What differs between options is whether that review is of the host, or of
  the host and of how long it stays.
- **Sources that are not a vendor's.** A comparison also reads reviews, benchmarks and
  third-party write-ups. The list holds only a vendor's own documentation or release host, so
  these stay out of reach whichever option is chosen.
- **Not examined.** How often a question has been held up by a missing host, and whether the
  pages in question are also on a host already listed.

## Options

- **Keep the list closed.** A host is added by hand when a task needs it, as today. Nothing
  new to build and no entry outlives its need unless someone forgets. A question stalls until
  the maintainer adds the host, and the entry is permanent by default.
- **An entry tied to a record.** `for:` also takes the name of a `working` decision or an open
  exploration. The drift check fails the entry once that record is accepted, deleted or retired,
  and the maintainer then makes it a component entry or removes it. It costs a new kind of
  `for:` value, a check, and a rule for when a record counts as the owner. The entry still needs
  the maintainer's review, and the check means it cannot linger unnoticed.
- **A time-limited entry.** An entry carries an expiry date and the check fails after it. It
  needs no record, and a date is a guess at how long a question lives.
- **A second list for candidates, held to a stricter path.** Entries are limited to a
  documentation path on the host and cleared when the record they name ends. It keeps the
  component list as it is, and it is a second thing to maintain with the same cost as the
  entry tied to a record.

## Leaning

An entry tied to a record, since the thing that makes a candidate's documentation worth
reading is the same thing that ends it, and the check can see that. What would change it: the
review of each such entry turning out to be the real cost, in which case the closed list with a
quick path for the maintainer is the smaller change.
