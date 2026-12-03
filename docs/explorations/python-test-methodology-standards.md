---
id: EXP-python-test-methodology-standards
title: "Should this repo's Python tests use property-based testing?"
type: exploration
status: open
summary: "Whether property-based tests should join the repo's Python tests, and for which code."
topic: repository-tooling
---

# Should this repo's Python tests use property-based testing?

The [steps for building a Python test](../topics/testing/python-tests.md#building-a-test-and-keeping-the-suite-small) have been compared with published guidance and a sample of the suite checked against it. Property-based testing needs more than a rule in a topic doc and is not decided.

## What bears on it

- Property-based testing would find cases a table of examples misses. Hypothesis saves a failing input to a local example database, and its documentation says to pin an input that must always run with `@example` rather than rely on that database.
- Still to read: the books themselves by Beck (*Test-Driven Development*), Meszaros, Osherove and Okken. The comparison used published articles, documentation, chapters that are free to read and summaries.
- Still to check: which decision logic a table covers only in part, and so would gain from generated inputs.

## Options

- **Add property-based tests to the decision logic.** It adds a dependency, which needs a lock change, and may not fit code whose inputs are files and repositories.
- **Add none.** A table of examples stays the only form, at no cost.

## Leaning

None until there is a case: a defect that a table of examples missed and a stated property finds.
