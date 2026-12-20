---
id: ADR-0028
revision: 1
type: adr
title: Doc metadata and governance
short: Doc metadata
solution: YAML frontmatter on every record and project, and generated indexes
summary: How docs carry machine-readable metadata and how index tables stay current without hand edits.
topic: documentation-process
status: working
---

# 0028. Doc metadata and governance

## Problem

Decisions and projects need metadata a script can read, and the tables that list them need to stay current. Without it, a reader finds a record's state only by reading prose, and every added project or changed status is a hand edit to an index.

## Context

`docs/projects/README.md` and the decision index required an edit each time a record was added or changed state. That repeated toil is what is worth automating, not a hypothetical one.

The docs checks read markdown as text with regular expressions, which are fragile around Mermaid content: a stray `+` at a line start has already been read as a list marker, and a Mermaid block right after a heading can break table matching. Mermaid itself works in this repo, so the fix is where generated Mermaid content lives, not avoiding it.

NIST SP 800-53 alignment was decided in this record at revision 0 and is now [ADR 0128 (NIST-guided posture)](0128-nist-guided-posture.md), a different problem that this one stands without.

## Decision

Every decision and project carries YAML frontmatter, validated on every commit, and the index tables are generated from it.

- **Frontmatter is minimal.** It holds what a script needs to list a record and check its state: an identity, a title, a type, a status scoped to the type, and a one-line summary where a generated table needs one. The fields and the values of each status are in [`doc-checks.md`](../topics/documentation/doc-checks.md), not here.
- **The open assumptions stay prose.** A record's Assumptions section is authoritative. A generator may count open entries and must not copy them into a field, because a claim's "breaks if wrong" and "checked by" do not compress into a list.
- **Generated indexes replace hand-edited tables**, and no new root index is built.
- **Generated Mermaid lives in its own file**, never injected beside content a regular expression parses.

## Alternatives considered

- **A root `INDEX.md`.** A hand-kept index repeats the edits it was meant to remove.
- **A `depends_on` field and a generated dependency graph.** Checked against the in-flight set, most cross-project relationships were soft coordination or unresolved forks, so the graph would have flattened the distinction that matters, and no document ever filled the field. It was dropped, and the one live fork got a direct cross-reference.
- **An `assumptions_remaining` array.** It loses the "breaks if wrong" and "checked by" detail.

## Consequences

A doc missing its frontmatter, or with it malformed, fails the build instead of drifting. What runs and what each check catches is in [`doc-checks.md`](../topics/documentation/doc-checks.md#doc-index-generation) and [its drift check](../topics/documentation/doc-checks.md#docs-drift-check).

## Invariants

- Every decision and project has frontmatter that a check validates.
- A generated table is never edited by hand.
- Generated Mermaid is kept apart from regex-parsed content.

## Non-goals

A root index, a dependency graph, and any machine-readable form of a record's assumptions. NIST alignment is not decided here.

## Reconsideration triggers

- A generated view needs a field the frontmatter does not carry and prose cannot supply.
- A check that parses markdown as text breaks on generated content again.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 1 | | Doc metadata and generated indexes only; NIST alignment and the schema specification are removed. | NIST orientation is a separate problem, now ADR 0128, and the field list belongs in a topic doc. |
| 0 | 2026-09-21 | The first solution. | |
