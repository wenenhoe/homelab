---
id: ADR-NNNN                 # the lineage: one per problem; matches the file name
revision: 0                  # the current generation; raised by one with a log row when the Decision changes
type: adr
title: "The problem, stated without naming a solution"
short: "The problem in a few words"   # one line, at most 40 characters, unique across lineages; the file name's slug
solution: "This revision's answer, in one line"
summary: "One line on what the problem covers; feeds the generated index"
topic: repository-tooling    # one of TOPICS in tools/doc_scripts/doc_frontmatter.py
status: working              # working | accepted | retired
weight: light                # no Invariants, Non-goals or Validation, and a short body
---

# NNNN. Problem title

For a decision that touches no trust boundary, credential or recovery path and takes one pull request to reverse. Anything bigger uses
[`TEMPLATE-single-file.md`](TEMPLATE-single-file.md); anything the code already makes obvious is a topic doc or a convention, not a decision.

## Problem

What has to be true, independent of any solution.

## Context

The facts that decide it, in a few lines.

## Decision

The solution, stated plainly: why, not how.

## Alternatives considered

Every option that lost and the reason it did.

## Reconsideration triggers

What would reopen it.

## Revision log

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | | The first solution. | |
