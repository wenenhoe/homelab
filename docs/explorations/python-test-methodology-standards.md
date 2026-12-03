---
id: EXP-python-test-methodology-standards
title: "Which published unit-testing methods should this repo's Python test rules be checked against and adopt?"
type: exploration
status: open
summary: "How the draft rules for building Python tests compare with published guidance, and which of that guidance the repo should adopt."
topic: repository-tooling
---

# Which published unit-testing methods should this repo's Python test rules be checked against and adopt?

The repo has a draft method for building Python tests ([`python-tests.md`](../topics/testing/python-tests.md#building-a-test-and-keeping-the-suite-small)), written from its own experience of a suite that grew faster than what it guarded. Published guidance on unit testing, and on Python and pytest in particular, has been used only in parts: the test pyramid, the sizes of a test, the order of doubles, FIRST, boundary values. What it says about the rest has not been read against the repo's rules or its tests. Which guidance applies, and what it changes, is found by reading it, not by choosing now.

## What bears on it

- The draft's steps are: find the test that already holds the behaviour; write cases from behaviour; one test for a rule over many files; pin only what a person or script acts on; spend a slow test only on what a fast one cannot see; read for redundancy and cost before committing; measure by cost and assertions.
- What the suite showed that the draft answers: a count inflated by one test id per file, tests that pinned message wording, tests that repeated another's assertions, and a per-test mutation comparison that could not by itself say which tests were redundant.
- Sources to read, each for what it says about the steps above and what it would change:
  - *Software Engineering at Google*, the chapters on testing, unit testing and test doubles, and the Google Testing Blog: test size, behaviour over implementation, change-detector tests, how much to double.
  - Martin Fowler's pieces on the test pyramid, test doubles, "Mocks Aren't Stubs", unit tests and test coverage.
  - Kent Beck's *Test-Driven Development* and his test desiderata: what properties a test should have and how they trade against each other.
  - Gerard Meszaros, *xUnit Test Patterns*: the catalogue of test smells (fragile, obscure, duplicated and slow tests) and their fixes.
  - Roy Osherove, *The Art of Unit Testing*: naming, and what a unit is.
  - The pytest documentation on good practices, fixtures and parametrization, and Brian Okken's *Python Testing with pytest*.
  - The ISTQB foundation syllabus on test design (equivalence partitioning, boundary values, decision tables).
  - Property-based testing with Hypothesis, for the decision logic that a table of cases covers only in part.
  - Published work on mutation testing in practice, for how it is used to find missing assertions and where it misleads.
- Still to check: whether any of these contradicts a rule the repo already holds in [`conventions.md`](../topics/engineering/conventions.md#python-unit-tests), [ADR 0069](../decisions/0069-how-python-unit-tests-are-written-and-run/revision-000.md) or [ADR 0070](../decisions/0070-what-a-unit-tests-doubles-are-bound-to/revision-000.md).

## Options

- **Keep the repo's own steps and add what the reading finds as checks or rows.** Cheapest. It risks keeping a method that is only as good as one suite's experience.
- **Adopt one framework as the checklist,** for example a published list of test properties, and read each module's tests against it. The review is repeatable, and the cost is a pass over the existing tests and the chance that a property is a poor fit for a repo of operations code.
- **Add property-based tests to the decision logic.** It finds cases a table misses. It adds a dependency, which needs a lock change and a decision on how a failing generated case is kept as a regular test, and it may not fit code whose inputs are files and repositories.
- **Add an automated check on growth,** such as a limit on the time of the slow files or a warning when a rule is parametrized over the repo's own files. It holds the discipline without a reviewer; it needs a threshold that is not a figure copied into a doc.

## Leaning

Read the sources first, make the checklist from what applies, then check a sample of modules against it before changing any rule, so the checklist is shown to find real problems and not only to restate what the repo already does. The draft stays marked as a draft until that sample has been checked.
