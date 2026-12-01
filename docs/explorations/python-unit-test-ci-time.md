---
id: EXP-python-unit-test-ci-time
title: "How should the wall time of the Python unit tests in CI be cut?"
type: exploration
status: open
summary: "Whether to cut the job's wall time by sharding it across runners, running more workers than cores, trimming tests further, or running only the tests a change can affect, now that trimming the slowest tests could not be seen in the job's own timings."
topic: repository-tooling
related: [ADR-0069]
---

# How should the wall time of the Python unit tests in CI be cut?

The `python-unit-tests` job runs the whole suite for a change anywhere in the paths [`detect-changes-filters.yml`](../../.github/detect-changes-filters.yml) lists for it, and takes two to three minutes. A series that cut the slowest tests removed 55 to 85 seconds of serial time, and its effect is not visible in the job's timings. So the question is where a saving that does show is, and whether it is in the tests, the workers, the runners or the choice of what runs.

## What bears on it

- The job runs `uv run pytest ansible/tests/ tools/tests/ -v -n auto --dist worksteal` ([`pr-checks.yml`](../../.github/workflows/pr-checks.yml)); [the conventions](../topics/engineering/conventions.md#python-unit-tests) require a test to run in any order and beside any other. One `tools/**` glob gates it, in place of a list of packages that was forgotten for new ones, and a test fails when a directory under `tools/` is not matched.
- The runner has four cores and 16 GB, the same as the machine the timings below were first measured on, and the two agree: a suite of about 5,500 tests took 72 to 92 seconds on the runner and about 90 on that machine.
- From the job's own records, the `pytest` step took 160 to 229 seconds before `-n auto` (4,000 to 5,300 tests, 33 to 43 ms a test) and 72 to 92 seconds the day after it. It has grown since, as the suite did (5,300 to 7,200 tests, 35 percent more) and as heavier tests arrived: 110 seconds at 6,300 tests, 132 at 6,700, 126 to 170 at 7,100 to 7,200.
- The records of one suite vary. Three runs of 7,190 to 7,196 tests took 126, 142 and 159 seconds, so a saving of 15 to 25 seconds does not show in one run against another. Before `-n auto`, neighbouring runs of a suite of similar size differed by about 5 percent.
- Everything outside `pytest` takes 7 to 19 seconds, 12 on average, about 8 percent of the job: the checkout, `uv` and the job's own steps.
- The suite is CPU-bound. On four cores, the sum of the per-test durations at four workers is 407 seconds against 347 serial, so the workers compete for the cores: the tests that scan the real tree or drive a browser run 20 to 40 percent longer. Wall time is close to the total work divided by the cores, and one serial second removed buys about a quarter of a second.
- No test takes more than five seconds. Three directories hold 61 percent of the time:

  | Directory | Serial seconds | What the time is |
  | :--- | ---: | :--- |
  | `tools/tests/doc_site` | 83 | A real browser at several widths |
  | `tools/tests/opnsense_seed` | 65 | Running `update_gateway.sh` against a fake API; a full run of the script is about three seconds, and the rest is waiting |
  | `tools/tests/land_series` | 64 | Git subprocesses on a fake repository, about 0.27 seconds a test |

  `tools/tests/ci` (33), `ansible/tests` (22) and `tools/tests/scratch_run` (21) follow.
- On four cores, `-n 6` took 97, 99 and 99 seconds against 117, 118, 120 and 125 at `-n 4`, and `-n 8` and `-n 12` took 102 to 104. The `opnsense_seed` tests wait more than they compute, so a worker in one leaves a core idle.
- A map from each test file to the repository files it opens, lists or passes to a subprocess can be recorded with an audit hook, one process per test file. Applied to the 70 pull-request merges that triggered the job most recently, selecting the test files whose reads include a changed file, or whose listed directory gained or lost one, ran a median of 2 percent of the test time, a mean of 7 and a ninth decile of 12, and fell back to everything for two merges (the lockfile). Whether a skipped test would have failed was not checked.

## Options

- **Shard across runners.** Run the suite as N jobs, each with `-n auto` on its own four cores. With 12 seconds of setup against a CPU-bound step, the job takes about 12 plus the step divided by N: for the 142-second step of the latest run, about 83 seconds with two shards and 60 with three, against 154 now. It is the one option that adds cores.
  - A shard is a partition, not a filter: every test file runs in exactly one shard, so the guarantee of the single job holds. What can go wrong is a file in no shard, or a shard that never reports.
  - A few files dominate the time (`test_update_gateway.py` is 53 seconds, `test_land_landing.py` 50), so a hash of the file path is luck and not balance. On the serial per-file times, two shards split 39 and 61 percent under one hash function and 48 and 52 under another, and three split 48, 14 and 38 under the first. A table that assigns each package to a shard by its recorded time splits two shards 50 and 50 and three 33 each, as well as a table over files does, so the unit of the table can be the package.
  - A table alone would be forgotten for a new package, as the package list was. An unlisted package goes to a shard by a hash of its name, so a new package lands in some shard without an edit, and the table only has to be kept for balance.
  - The assignment sits in `pytest_collection_modifyitems` of a conftest at the root (`ansible/tests` has none). A test checks it against `pytest --collect-only`: every collected file is in exactly one shard.
  - The `main` ruleset requires the job by name, and rulesets are not in the repository, so a matrix needs a gate job that keeps the name, as [`matrix_gate`](../../tools/ci/gates/matrix_gate.py) does for the others. A skipped required job counts as passed, so the gate has to fail when a shard did not report. Each shard is a runner's minutes, and the runners' concurrent-job limit is not known here.
- **More workers than cores.** Fix `-n` above the runner's core count. One line, no change to what runs, and about 20 seconds on the same four cores, which is 15 percent and within the spread of one run against another. It also applies inside each shard. The update tests keep to margins of one to two seconds, and more contention makes a test that depends on timing more likely to fail.
- **A job of its own for the browser tests.** The `doc_site` tests need Playwright and a browser and are 24 percent of the work, so two jobs would finish in about 12 plus 76 percent of the step, about 120 seconds, against 83 for an even split of two.
- **Trim more tests.** The profile is flat, so each saving is small and a quarter of it shows in wall time. What is left is waiting in the update and importer tests, whose floor is a real run of the script, git work in `land_series`, and the browser.
- **Run only the tests a change can affect.** Select test files from a map generated on `main`, so no list is kept by hand. A test runs when its own file changed, when a file it read changed, or when a directory it listed gained or lost a file. The map need only be right for the base commit, since a test whose reads change must have read a file that changed, and so is selected. Everything runs when the lockfile or `pyproject.toml` changes, when a test file has no entry in the map, or when there is no map.
  - The selection can be a conftest hook. `pytest_collection_modifyitems` deselects through `config.hook.pytest_deselected`, so the run reports what it skipped. `pytest_collection_finish` checks that every collected file has an entry, which is the check by pytest's own discovery that nothing is left out.
  - Recording the reads cannot be done reliably inside one process, because a module imported by an earlier test is not read again by a later one.
  - The map has to be generated on `main` and fetched by the pull request, since a committed generated file would conflict.
  - Reads it cannot see: the target of a symlink (the fixtures link into `docker/`), what a subprocess opens inside itself (the shell scripts the tests drive), and the installed versions of tools and libraries.
  - A per-package list kept by hand lost already.

## Leaning

Sharding is the only option that shows against the job's spread, and it keeps the run-everything guarantee, so it is the first to build: two shards, packages assigned by a table of recorded times with a hash of the package name for any package not in it, a test that every collected file is in exactly one shard, and a gate that fails when a shard did not report. `-n 6` per shard is worth a trial beside it since it is one line. Selection is worth it only if the job stays long after those, because it is the one option with a way to skip a test that should have run; if it is built, a full run on `main` after each merge and on a schedule would catch a miss. Trimming more tests is not worth a series of its own.

## What has to be checked first

- The concurrent-job limit and the minutes available, since each shard is a runner.
- The spread of one run against another on the runner, from five or more runs of one commit with `-n 4` and `-n 6`, since a single pair cannot show 20 seconds.
- Whether the shards come out balanced under the table on the runner and not only on the serial times here, where the workers of one job compete for the cores, and what a gate job that keeps the required name does when the path filter skips every shard.
- For selection: whether any failure in the history of `main` falls outside what the map would have selected, and what the symlinked fixtures and the scripts the tests run add to the map.
