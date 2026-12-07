# Agent Review

A review by `repo-reader` ([read-only subagents](hosted-sessions.md#read-only-subagents)) of the rules that no script decides. It is read before a series is delivered, and it changes nothing. A rule a script holds is not re-checked here, and a rule from another rulebook is reported as one line, "out of scope, for" the rulebook it belongs to.

## Asking for one

The session gives `repo-reader` one subject, one checklist below, and the format below. A second subject is a second spawn, so several series, or several Molecule scenarios, are read in parallel and each report stays small. A mechanical edit repeated across many roles is read in a sample of three or four of them, not all. The checklist is read from its doc, not pasted into the prompt, so the rule has one home. `repo-reader` has no git, so the session saves the series' diff to a file outside the checkout and names it, with the files and line ranges the change touches, and the reviewer reads the current files for what they say.

**The subject is what the change touches.** For a series that is its diff and the scenarios or tests those lines belong to, not the whole role or file. A finding is judged against the checklist of its subject: how a test or scenario behaves is for the Python or Molecule checklist, and the Series checklist reads the shape of the series. A reader asked about a whole role finds the gaps that were there before the change, which the series may not be allowed to close. Reading a whole subject is a calibration and is not counted in [the tally](#keeping-a-checklist).

**The format.** Each finding names the rule it applies (the doc and heading), cites `path:line` in the file as it is now and not in a diff hunk, and says whether a script could decide it. A subject with no finding says what was read. A finding holds one claim, so a report that packs several is split before it is judged. The session opens every cited line before relying on a finding, and says in its handover which findings came from the reviewer and what became of each:

- **Acted on:** the session changed the series because of it.
- **Valid, outside this change:** the line says what the finding claims, and the gap is not one the series made or is allowed to close. The handover lists it, and the maintainer decides whether it becomes a task or is dropped.
- **Dismissed,** with one reason: wrong, because the citation or the claim is false, a duplicate of a script (named), already justified by a stated reason in the code or docs, or taste. Taste means no rule in the docs supports the finding: a finding whose line and claim are true and that a documented rule supports is valid, however small its effect.

A finding that repeats another counts once, and so does one claim made of several files. A check that a rule requires to be explicit is not a finding for being partly redundant with another that would also notice: the reviewer reports it as valid and the session decides.

## Series

Subject: a finished series, read before delivery. Rules: [cutting a series](writing-a-series.md#cutting-a-series) and [naming a layer](writing-a-series.md#naming-a-layer).

- Each commit is one logical change that stands alone.
- A change's tests and the docs that describe it ride with it, and a docstring or doc line does not describe a state that a later commit of the series brings about.
- No commit of the series is a fix-up of another.
- Each layer past the first has one of the four reasons, stated, and a layer that has none is commits of the one before.
- The slug names the theme, and the title names what the whole layer is for.

Not read: the commit form, the stop list, the scope and the base, which [`deliver_series`](delivering-a-series.md#what-it-does) refuses.

## Molecule

Subject: the scenarios of one role, and the fixtures they use. Rules: [scenarios on a platform](../testing/ansible-tests.md#scenarios-on-a-platform), [scenarios on the control node](../testing/ansible-tests.md#scenarios-on-the-control-node), [fixtures for hardened containers](../testing/molecule-fixtures.md#fixtures-for-hardened-containers), [`app_catalog` entries](../testing/molecule-fixtures.md#app_catalog-entries) and [the shared rules](../testing/ansible-tests.md#rules-shared-with-python-tests).

- A side effect is asserted, not only an exit code.
- A control matches the message the real refusal prints, and a negative path asserts the failed task. A cleanup task that tolerates failure asserts its result. An absence check has a control that shows its search can match, and does not assert a finished migration.
- A read that fails has a scenario that makes it fail for another reason than the expected one.
- Each branch of the role's contract that a scenario can reach has a case.
- A behaviour is tested once, at the lowest layer that shows it. A repeat that states what only the scenario shows, such as real S3 or `gpg`, is not a finding.
- A fixture is derived from the production config, an app with a production counterpart takes its catalog entry from the real catalog, whether it is typed out or stubbed through `combine`, and a hardened fixture mirrors production's hardening.
- Setup sits in `prepare.yml` and not `converge.yml` where the role only needs it to exist, and a retry covers what the environment can fail and not what the role should.

Not read: the matrix, the idempotence table, the image variables and pins, the helper names, and the shape of a control-node scenario's `molecule.yml`, which scripts and the docs-drift check hold or which a reader finds in one look.

## Python and shell tests

Subject: one test file and the code it tests, or the tests a change adds. Rules: [what a test of a decision covers](../testing/python-tests.md#what-a-test-of-a-decision-covers), [qualities of a good test](../testing/python-tests.md#qualities-of-a-good-test), [building a test](../testing/python-tests.md#building-a-test-and-keeping-the-suite-small), [when a test is redundant](../testing/python-tests.md#when-a-test-is-redundant), [the Python unit test conventions](conventions.md#python-unit-tests) and, for a Bats file, [the shell test conventions](conventions.md#shell-tests).

- Each test ends in an assertion on an outcome the code decides, not a value the stub handed back and not a call whose arguments are unchecked.
- A test has one behaviour and fails for one reason, and its name says the case and what must hold.
- A double is the real object first, then the real one with its I/O replaced, then one bound to the real interface.
- Each class of input and both sides of each edge have a case, every branch has a case that takes it, and a loop is tried with a skipped item before one that is not.
- An argument that carries a guarantee is asserted: a timeout, a file mode, `check=False`, `verify=`. A failure is tested for what the code does next, and cleanup on the failing path.
- A test is not redundant: it does not repeat another test's behaviour in the same class of input, assert what another assertion implies, or repeat a collaborator's cases through its caller.
- Nothing is tested that the rules leave out: a constant, a message's wording, what a library does, a value copied from a data file, a finished migration.
- A test over the repo's files asserts that it found something, and a slow test states what a fast one cannot show.
- An assertion can fail for the reason its test names: a substring check that also matches an unrelated string is not one.
- In a Bats file: the script has a branch that decides an outcome worth protecting, a stub's behaviour varies by an environment variable and not a second stub, a call is asserted by its whole logged line, and a refusal has a control that proves the log or output searched holds what the pattern looks for.

Not read: a test with no check, a `sys.path` edit, a `TestCase` or `subTest`, a broad `raises`, a `raises` block of more than one statement, and a unittest-style assertion, which `test_test_style.py` and Ruff hold, and a bare mock call, which the style check no longer counts.

## Decision records

Subject: the changes a finished series makes to `approved` or `accepted` revisions. Rules: [assumptions](../../decisions/README.md#assumptions), [editing a revision](../../decisions/README.md#editing-a-revision), [diagrams and tables](../../decisions/README.md#diagrams-and-tables) and [compacting accepted records](../../decisions/README.md#compacting-accepted-records).

- A change to an `accepted` revision is one of: an appended open assumption, a diagram or table, a short name in a link's text, a link target or moved-file note, or metadata. Any other change is reported with its line, whether or not a trailer is present.
- A section of an `accepted` revision outside the frozen ones (Context, Alternatives, Consequences, Validation, revision notes) is not cut or reworded unless the series says the maintainer asked for the condensing.
- A diagram or table added to either state restates the prose and adds no claim, and the sentence before it says it shows the design as decided.
- An `Editorial-Fix:` trailer names a typo or a fact that was wrong at the time, not a change of meaning.
- A change to the Decision of an `approved` revision that a project builds on is reported, since that project stops under [its stop conditions](../../projects/README.md#stop-conditions).

Not read: a change to a frozen section of an `accepted` revision without the trailer, a status or `superseded` cut, and the assumption gate, which `check_accepted_records.py` and `check_doc_drift.py` hold.

## Keeping a checklist

A checklist stays while at least half of its judged findings are valid and no more than one in five are wrong. Series, Molecule, and Python and shell tests have each had more than ten findings judged and meet that. Decision records has not, and is tried under the same terms: each series it fits carries its findings, until ten are judged. A checklist that misses either share is removed from this page.

The handover of each series carries the findings, what became of each, and the number of spawns. The share acted on is read against the spawns it took. A kind of finding acted on three times, or found in three spawns of one series, is made a script check when a script can decide it. The maintainer may ask for the reviewer's own report behind any dismissal, and keeps the tally.
