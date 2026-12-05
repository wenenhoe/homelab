# Python Tests

Which tests a change to the repo's Python needs, what each kind asserts, and how the suite is measured. The code under test is `tools/` and the Python under `ansible/` (filter plugins, module utilities, the `secrets` role's library, `ansible/scripts/`); the tests are `tools/tests/` and `ansible/tests/`. Where each kind of fact lives:

| Doc | Holds |
| :--- | :--- |
| This page | Which behaviours get a test, the kinds of test, when a test is redundant, and how coverage and mutation results are read. |
| [`conventions.md`](../engineering/conventions.md#python-unit-tests) | How a test is written: style, variants, parallel runs, fixtures, doubles, assertions, inputs. |
| [ADR 0069 (Python test style)](../../decisions/0069-how-python-unit-tests-are-written-and-run/revision-000.md), [ADR 0070 (Test doubles binding)](../../decisions/0070-what-a-unit-tests-doubles-are-bound-to/revision-000.md) | Why the style and the doubles are what they are. |
| [`ansible-tests.md`](ansible-tests.md) | Which layer an Ansible change is tested at, of which a filter or static pytest is the Python one. |
| [`mutation-testing.md`](mutation-testing.md) | When a mutation run is worth making and why its output stays private. |

A rule here that a test does not meet is fixed. A few are checked by [`test_test_style.py`](../../../tools/tests/ci/test_test_style.py); the rest are for the author and the reviewer, and say so.

## What the suite is

Every test runs in one process, on `tmp_path` and test doubles, in milliseconds to a few seconds, with no network, no daemon and no wall-clock wait. In the sizing of *Software Engineering at Google* (small, medium, large by the resources a test uses, not by how much code it reaches) that is the small size, and it is what lets the suite run in parallel and in any order ([parallel runs](../engineering/conventions.md#python-unit-tests)). Two shapes use a little more and stay few, each with a reason:

- A test that starts a **subprocess** because the code under test is a command that replaces itself or reads its own process (`cd_agent.toolchain`'s `os.execvpe`). Coverage follows it ([below](#coverage)); a mutation run does not.
- A test that builds a **throwaway git repository** because the code under test is a `git` wrapper whose behaviour is what git does (`deliver_series`, `land_series`, the doc checks that read history). A double for `git` would assert the double.

Anything that needs a real daemon, host or container is not a Python unit test: it is a [Molecule scenario](molecule-testing.md), a [CI gate](../engineering/ci/gates.md) or a [Bats test](shell-tests.md).

This follows the test pyramid ([Fowler, *TestPyramid*](https://martinfowler.com/bliki/TestPyramid.html)): many fast tests of decisions at the bottom, few slow ones above them. The suite is the bottom of this repo's pyramid; the Molecule matrix is its middle.

## Which tests a module gets

A function or command is tested by what it **decides**, so a module with no branch (it only assembles one `docker run` argv) gets one test that pins the argv, or none when the code reads as the test would. Ask in this order and take the first kind that fits; a module often has several.

| Kind | Code | What a test asserts | Doubles |
| :--- | :--- | :--- | :--- |
| **Decision logic** | A parser, planner, classifier, validator or renderer: a function of its arguments (`ci.scope`, `renovate_merge.checks`, `deliver_series.plan`, the filter plugins) | The returned value or the raised error, for each [class of input and each edge](#what-a-test-of-a-decision-covers) | None: the real function on a table of cases |
| **Boundary adapter** | Code that calls Vault, B2, OCI, SSH, GitHub or a registry (`cloud_credentials`, `openbao_utils`, `rebuild_check`) | The request it makes (path, arguments, timeout), what it returns or raises for each response it can get, and that nothing is sent after a failure | The real client object with only its I/O replaced ([conventions](../engineering/conventions.md#python-unit-tests)) |
| **Command** | A `main()` or `__main__` that parses arguments and dispatches | Each branch of the dispatch: which collaborator ran with what, the exit status, what went to standard output and what to standard error. It does not repeat the collaborator's own cases | The collaborators, bound to their real signatures |
| **Orchestrator** | Code that sequences steps over files or processes (`deliver_series`, `land_series`, `scratch_run`) | The state after: files written and their mode, refs moved, the order of effects, and that cleanup ran on every exit, including a failure in the middle | `tmp_path`, a real repository where git is the subject, doubles for the machine's tools |
| **Repo invariant** | A property of the checked-in files that no single module's tests would notice losing: a workflow's permissions, two pins that agree, a hook that names a module that exists | The property, on the real file, with a docstring that names the invariant and what breaks without it. The checker itself gets a test on synthetic input, so one that stopped seeing anything fails | None; it reads the tree |
| **Test support** | A fake with behaviour of its own (`FakeVault`) or a builder other tests rely on | That it behaves as what it stands for does: the same errors, the same state changes. A fake nobody checks drifts, and every test that uses it drifts with it | None |

A file in another language (a template, a stylesheet, a shell script, a workflow) is checked by what it does: run or render it; where it cannot be run, parse it; match its text only where neither works, and say why in the test.

The Ansible-side equivalents are in [`ansible-tests.md`](ansible-tests.md#filter-plugins); this page does not repeat which layer to choose there.

## What a test of a decision covers

These are the black-box techniques of the ISTQB syllabus, applied to the code in this repo. The test asserts the behaviour for each; a test that reaches the same line with an assertion that cannot fail does not cover it.

- **One case for each class of input, and both sides of every edge.** A limit written `>` and one written `>=` differ only at the limit, so the limit is a case, and so are the value below and the value above. The commit count a layer may hold, the title length, the last number a series may take, how many files an error lists before it says "and N more": each is a table row on the edge.
- **Every branch has a case that takes it,** including the `else` that raises. A branch that nothing can reach is deleted, not left to be covered by a hand-built input.
- **A failure is tested for what the code does next.** An error that is raised is matched by a distinctive part of its message ([`match=`](../engineering/conventions.md#python-unit-tests)); a failure that stops a run also asserts that nothing later happened (nothing written, nothing sent, the temporary file removed).
- **A loop is tested with an item that is skipped before an item that is not.** A `continue` that became a `break` passes every test that skips only the last item.
- **An argument that carries a guarantee is asserted:** a timeout, a file mode (`0o600` for a secret, `0o700` for the directory that holds it), `check=False` where the code reads the status itself, `verify=` on a client. These are one-token changes that turn a safeguard off and change no return value.
- **Cleanup is tested on the failing path,** since a `finally` that only runs when everything worked is not one.
- **What the operator reads and acts on is a behaviour.** A report that lists which key is an orphan, or a usage line that names the missing directory, is asserted by what it tells them. Wording that nobody acts on is not: a test that pins a sentence is a test that fails on a rewording and shows nothing else.

What does not get a test:

- A constant, a message's wording on its own, a log line, a docstring.
- What a library does. `requests` raising on a 500 is `requests`'s test; the code's mapping of that error to an outcome is ours.
- A pass-through of a value the code did not decide ([conventions: assertions](../engineering/conventions.md#python-unit-tests)).
- A value copied from a data file, such as a count, a version or a list of names. Assert how the values relate: every entry has what it needs, two files agree, the set is not empty. The exception is a value that is itself a safety decision, where changing it should take a second, deliberate edit; the test's name says what the value protects.
- That a finished migration stays finished, such as an old name or location being absent. Where input in an old form must still be refused, the code that reads it refuses it, and that refusal is tested like any other.
- A private helper by itself, when the public function that calls it reaches every branch. Test the private name only when it is the one seam a case can be built through.

## Qualities of a good test

These are the properties industry guidance agrees on, and each is a rule this repo already holds or one that follows from them. The repo's own form is in [`conventions.md`](../engineering/conventions.md#python-unit-tests).

| Property | In this repo |
| :--- | :--- |
| **Fast, isolated, repeatable, self-validating** (FIRST) | No wall-clock wait, no fixed port, no shared state, no order; the result is the assertion, never a person reading output. A test that needs a clock takes the one the code under test already takes as an argument. |
| **One behaviour, named as a sentence** | `test_a_blank_value_does_not_stop_the_entries_after_it`: the name says the case and what must hold, so a failing id is a bug report. |
| **Arrange, act, assert** (Given, when, then) | Setup in a fixture or the first lines, one action, assertions last. Two actions in one test are two behaviours unless the second is what the first set up. |
| **Behaviour, not implementation** | Assert what a caller can observe. A test that breaks when the code is refactored and nothing changed for a caller is asserting the implementation. |
| **Readable before it is shared** (DAMP, not DRY) | A case written out in full beats one assembled from three helpers. A helper that two files need goes in a [helper module](../engineering/conventions.md#python-unit-tests); a helper for one test is inlined. |
| **A double that cannot lie about the interface** | [ADR 0070](../../decisions/0070-what-a-unit-tests-doubles-are-bound-to/revision-000.md): the real object first, then a double bound to the real signature. The ordering is Fowler's and Google's: a real object, then a fake, then a stub, then a mock. |
| **Fails for one reason** | A test that can fail for two unrelated reasons points at neither. |

## Building a test, and keeping the suite small

A suite is sized by what it costs to run and to change, not by how many tests it holds: a cheap test of one decision costs almost nothing, while a test that starts a browser, a repository or a wait costs every run, and a test that pins wording costs every refactor. The steps keep both costs down.

1. **Look for the test that already holds the behaviour.** Before writing one, find the tests of the same function. A new outcome is a new test; a new input of an outcome already tested is a row in that test's table; a stronger assertion on an outcome already tested is an edit to that test. A second test with the same assertions is a duplicate even when its setup differs.
2. **Write the cases from the behaviour, not from the code or from a tool.** List what the function decides, the classes of input that decide it differently and the edges between them ([what a test of a decision covers](#what-a-test-of-a-decision-covers)); each is one test or one row. A line that no case reaches is read first for a missing behaviour, and only then for a missing test.
3. **A rule over every file, workflow or directory is one test.** It collects the offenders and asserts the list is empty, so a failure names them all and the number of tests does not grow with the number of files. [`subtests`](../engineering/conventions.md#python-unit-tests) serve where each case needs several assertions of its own. Parametrize over the classes of input of the code under test, never over the repo's own files.

   **It also asserts that it found something to check.** A search that matches nothing (a renamed directory, a step that now uses another action) leaves an empty list of offenders, or a loop that never runs, and the test passes. Assert that what was found is not empty, or that it holds an entry known to be there, in the test or in the one helper every caller goes through.
4. **Pin what a person or a script acts on, and no more.** A message is asserted by the fact it must carry (the name, the command to run, the path, the stream it goes to), not by its sentence; its case, its punctuation and its order of clauses are the author's. An argument passed to a collaborator is asserted when it is the decision (a timeout, `verify=`, a file mode, a flag that changes what runs) and not when it only forwards what the caller gave.
5. **Spend a slow test only on what a fast one cannot see.** A real subprocess, repository, browser or wait needs its reason in the test's docstring or its file's: the behaviour that a double would assert instead of showing. Cases that differ only in input go to the fast test of the decision, and the slow test keeps the one path through the machinery.
6. **Before the commit, see a new test fail and read it for redundancy and cost.** Break what it guards and watch it fail; a test that searches files or parses source can otherwise pass by finding nothing. Does a test of the same function make the same assertion? Does the name say what must hold? Would a refactor that changes nothing for a caller fail it? Does it need the time it takes?
7. **Measure the suite by cost and by assertions, and read the count only as a symptom.** A count that rises with the files rather than with the behaviours is a sign of a per-file expansion; a run time that rises is a sign of a slow test that could be a fast one. [Coverage](#coverage) is the floor and [mutation testing](#mutation-testing) finds assertions that are missing; neither is a target to raise by adding tests, and neither alone says a test can go.

### Where this differs from published guidance

The steps agree with the common advice to test behaviour through the public interface, to prefer a real object to a double and to push a check down to the smallest test that can make it ([*Software Engineering at Google*, unit testing](https://abseil.io/resources/swe-book/html/ch12.html) and [test doubles](https://abseil.io/resources/swe-book/html/ch13.html); [Fowler, *The Practical Test Pyramid*](https://martinfowler.com/articles/practical-test-pyramid.html)). Two pieces of that advice are not followed as written:

| The advice | Here | Why |
| :--- | :--- | :--- |
| No loops or conditions in a test | A repo invariant loops over what it finds, and asserts that it found something | The files it holds to a rule are not known when it is written, and one test per file is the growth step 3 avoids |
| Verify a call only when it changes state, not when it only reads | A boundary adapter asserts the request of a read too: the path, the mount, the arguments | A stubbed read answers whatever was asked, so a wrong path changes no returned value |

## When a test is redundant

A test costs its run time and the reading of it whenever the code changes, so a test that guards nothing another does not is removed or merged. It is redundant when one of these holds:

- **Same behaviour, same class of input, as another test.** Two tests that differ only by a value in the same equivalence class become one parametrized test; the table keeps the cases and loses the repetition.
- **It asserts only what another assertion in the same test already implies,** such as a length check immediately before an equality check on the same list.
- **It asserts nothing the code decides,** the three shapes the [conventions](../engineering/conventions.md#python-unit-tests) list: no assertion, a pass-through, a mock called with no arguments checked. Each is fixed by asserting the outcome, or removed.
- **It tests a fake or a fixture that nothing uses.**
- **Another check owns the rule.** A linter, a pre-commit hook or a required check that already holds it over every file (`zizmor` on workflows, a gate on the real tree) needs no test beside it. A gate's rules have their own cases; a test may still assert of the real tree what the gate cannot, such as that its scope reaches the files it is meant to. Before removing a test for this reason, break the real file the way the test would have caught it and see the other check fail.
- **It repeats a collaborator's cases through the caller.** The caller's test asserts that it passed the collaborator the right values and handled each answer; the collaborator's own file asserts the cases.

It is not redundant because it is cheap, because it passes, or because another test also reaches its lines. Coverage cannot show redundancy: two tests that reach the same line can assert different things about it. What can point at it is a per-test comparison of what fails when the code is changed ([mutation testing](#mutation-testing)), read as a list to check by hand and not as a verdict: a test of a whole path fails for every change on that path, so it overlaps the small tests of the same code without making them redundant, and an error case and a success case can fail for the same changes while being different behaviours. Remove a test only after reading it against the one that overlaps it and finding the same outcome asserted.

The same rule held over a family of files (the path filters of the workflows, the modules a bare `python3` runs) is one table in one test file, and a new member is a row in it.

## Coverage

Coverage says which lines and branches ran. It says nothing of whether anything asserted on what they did, so it finds a gap and never proves a test is good: a test that calls a function and asserts nothing covers all of it.

Measure with branch coverage, since a line-only figure counts an `if` as run when only one of its two outcomes was. The settings are in `[tool.coverage]` in `pyproject.toml`; the tool is not a locked dependency, so it is fetched for the run, as the mutation tooling is. From the repository root:

```bash
uv run --with pytest-cov pytest ansible/tests/ tools/tests/ -n auto --dist worksteal --cov
```

A report lists only the files below full coverage, with the lines and branches that did not run. For one package while working on it:

```bash
uv run --with pytest-cov pytest tools/tests/openbao_utils --cov=tools/openbao_utils --cov-report=term-missing
```

Reading it:

- **A low figure is a question, not a defect.** A line that did not run is a case with no test, a branch that cannot be reached (delete it), or code run where coverage cannot see.
- **A subprocess is measured** (`patch = ["subprocess"]` in the settings), so a test that runs a module as a command counts. What cannot be measured is code a container, a remote host or a script in another language runs.
- **A module that only a root-only or hardware-dependent test reaches** reads low where those tests are skipped, such as the namespace canaries without root. The skipped test is what covers it; the figure is not.
- **The `if __name__ == "__main__":` guard is excluded.** The `main()` under it is not: a command's dispatch is a decision.
- **100% is not the aim.** A line written only to satisfy a tool, or an assertion added to a test so a line counts, makes the suite worse. Google's published guidance reads a high figure as a floor that says little, and a low one as a prompt to look.
- **No CI step reads it, and there is no floor.** A figure that gates a merge is a decision about what a failing number blocks, and it would be recorded as one before it was added.

## Mutation testing

A mutation run changes the code under test one small step at a time (a comparison turned round, a constant moved by one, an argument dropped, a `continue` made a `break`) and runs the tests. A change no test fails on is a behaviour that nothing asserts, which coverage cannot find: the line ran, and nothing checked what it did. It is what tells a test that guards from a test that only runs.

It is run by hand with tooling kept outside this repository, never in CI, and its output stays out of every public surface: [`mutation-testing.md`](mutation-testing.md) says when a run is worth making, how to read a survivor and where its results go. What this page adds is how a survivor becomes a test:

| The survivor is | The test asserts |
| :--- | :--- |
| A comparison or a constant at a limit | The input at the limit and on each side of it |
| A dropped or changed argument (a timeout, a mode, a flag, a keyword) | That argument, on the call that matters |
| A `continue`, `break` or early return | A sequence in which the skipped item comes first and the next one is still handled |
| A `finally` or cleanup that no test fails without | The cleanup on the path that raises |
| A removed branch of a report | The line the operator needs, in the state that produces it |
| Message or label text alone | Nothing, unless a person or a script acts on that text |
| A function no test reaches | The function: it has no test |
| A change a test cannot see for the lack of a seam (the exact instant a clock is read) | Nothing: the code needs a seam first, or it is left |

A test written for one is committed as an ordinary test change and described by the behaviour it asserts, with no mention of how it was found.

Two things a run cannot see: code that a test runs in a separate process, which loads the unmutated copy, and a test that parses the source of the module it tests, which reads the rewritten copy. Both are tests of the repo rather than of behaviour, and both are listed as limits where the tool is described.

## Checks that hold the rules

[`test_test_style.py`](../../../tools/tests/ci/test_test_style.py) runs over every test file and fails on:

- a test function with no check. A check is an `assert` statement, a call to `pytest.raises`, `warns`, `fail`, `skip` or `xfail`, or a call to a function or method whose name starts with `assert`, `_assert`, `check`, `verify` or `expect`, including one inside a `subtests` case. A mock's bare `assert_called()` and `assert_called_once()` say nothing about the arguments, so they are not checks; `assert_called_once_with` is;
- an edit to `sys.path` in any Python file under the test directories, since the import roots are declared in `pyproject.toml`;
- a `TestCase` subclass or a `subTest`.

Ruff's `flake8-pytest-style` rules, the five `PT` codes `pyproject.toml` selects, fail a `pytest.raises` of a broad exception type with no `match=` (`PT011`), a `raises` block that holds more than one statement, so that the wrong line could raise (`PT012`), an assertion on the exception inside an `except` block, which passes when nothing is raised (`PT017`), a unittest-style assertion (`PT009`) and a fixture that yields with no teardown (`PT022`). `PT018` and `PT019` are not selected: they are style and say nothing about what a test asserts.

[`test_layout.py`](../../../tools/tests/ci/test_layout.py) fails on a test that imports `conftest` by name. `empty_parameter_set_mark` in `[tool.pytest]` fails the collection of a parametrized test whose list is empty, which pytest would otherwise report as a skip. What a script cannot decide stays with review: whether an assertion is on an outcome the code decides, whether a double is bound to the real interface, whether a case is on the edge, and whether a check over files [proves it found some](#building-a-test-and-keeping-the-suite-small).

## Where a test goes

| What it tests | File |
| :--- | :--- |
| A module `tools/<package>/<module>.py` | `tools/tests/<package>/test_<module>.py`; a package of several small modules may share a file named for what they do together |
| A command's dispatch | The module's file, in a class of its own (`TestMain`) |
| An invariant across files | `tools/tests/<package>/test_<subject>.py`, or `ansible/tests/` for one about Ansible's files ([static tests](ansible-tests.md#static-tests)) |
| What several test files share | A helper module with a name of its own (`_responses.py`) beside them, and a fixture in the `conftest.py` there; see [shared doubles](../engineering/conventions.md#python-unit-tests) |
| A filter plugin, or a module under a role's `library/` | `ansible/tests/test_<module>.py` ([`ansible-tests.md`](ansible-tests.md#where-a-test-goes)) |
