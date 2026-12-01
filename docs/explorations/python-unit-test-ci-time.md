---
id: EXP-python-unit-test-ci-time
title: "How should the wall time of the Python unit tests in CI be cut further?"
type: exploration
status: open
summary: "Whether the unit-test shards need cutting further, by running more workers than cores, trimming tests or running only the tests a change can affect, now that trimming the slowest tests could not be seen in the job's own timings."
topic: repository-tooling
related: [ADR-0069]
---

# How should the wall time of the Python unit tests in CI be cut further?

The unit tests run as [two shards](../topics/engineering/ci/pipeline.md#sharded-unit-tests), each on its own runner, after a job of one runner that took two to three minutes. Each shard took about 63 seconds on four cores here, against 117 to 125 for the whole suite. The question is whether that is enough, and what comes next if it is not: more workers than cores, fewer tests, or only the tests a change can affect.

## What bears on it

- Each shard runs `uv run pytest ansible/tests/ tools/tests/ -v -n auto --dist worksteal --shard N` ([`pr-checks.yml`](../../.github/workflows/pr-checks.yml)); [the conventions](../topics/engineering/conventions.md#python-unit-tests) require a test to run in any order and beside any other. One `tools/**` glob gates the job, in place of a list of packages that was forgotten for new ones, and a test fails when a directory under `tools/` is not matched.
- The runner has four cores and 16 GB, the same as the machine the local timings come from, and the two agree: a suite of about 5,500 tests took 72 to 92 seconds on the runner and about 90 on that machine.
- From the job's own records before sharding, the `pytest` step took 160 to 229 seconds before `-n auto` (4,000 to 5,300 tests, 33 to 43 ms a test) and 72 to 92 seconds the day after it. It grew with the suite (5,300 to 7,200 tests, 35 percent more) and with heavier tests: 110 seconds at 6,300 tests, 132 at 6,700, 126 to 170 at 7,100 to 7,200.
- The records of one suite vary. Three runs of 7,190 to 7,196 tests took 126, 142 and 159 seconds, so a saving of 15 to 25 seconds does not show in one run against another. Before `-n auto`, neighbouring runs of a suite of similar size differed by about 5 percent.
- Everything outside `pytest` takes 7 to 19 seconds, 12 on average: the checkout, `uv` and the job's own steps. Each shard pays it.
- The suite is CPU-bound. On four cores, the sum of the per-test durations at four workers is 407 seconds against 347 serial, so the workers compete for the cores: the tests that scan the real tree or drive a browser run 20 to 40 percent longer. Wall time is close to the total work divided by the cores, and one serial second removed buys about a quarter of a second.
- No test takes more than five seconds. Three directories hold 61 percent of the time:

  | Directory | Serial seconds | What the time is |
  | :--- | ---: | :--- |
  | `tools/tests/doc_site` | 83 | A real browser at several widths |
  | `tools/tests/opnsense_seed` | 65 | Running `update_gateway.sh` against a fake API; a full run of the script is about three seconds, and the rest is waiting |
  | `tools/tests/land_series` | 64 | Git subprocesses on a fake repository, about 0.27 seconds a test |

  `tools/tests/ci` (33), `ansible/tests` (22) and `tools/tests/scratch_run` (21) follow.
- On four cores, `-n 6` took 97, 99 and 99 seconds against 117, 118, 120 and 125 at `-n 4` for the whole suite, and `-n 8` and `-n 12` took 102 to 104. The `opnsense_seed` tests wait more than they compute, so a worker in one leaves a core idle. It has not been tried inside a shard.
- A map from each test file to the repository files it opens, lists or passes to a subprocess can be recorded with an audit hook, one process per test file. Applied to the 70 pull-request merges that triggered the job most recently, selecting the test files whose reads include a changed file, or whose listed directory gained or lost one, ran a median of 2 percent of the test time, a mean of 7 and a ninth decile of 12, and fell back to everything for two merges (the lockfile). Whether a skipped test would have failed was not checked.

## Options

- **More workers than cores.** Fix `-n` above the runner's core count. One line, no change to what runs, and about 20 seconds on the whole suite on four cores, which is 15 percent and within the spread of one run against another. The update tests keep to margins of one to two seconds, and more contention makes a test that depends on timing more likely to fail.
- **A third shard.** The job takes about the setup plus the step divided by the shards, so three shards would take about 12 plus a third of the whole step. It costs a runner and a third table list, and the balance has to be timed again.
- **Trim more tests.** The profile is flat, so each saving is small and a quarter of it shows in wall time. What is left is waiting in the update and importer tests, whose floor is a real run of the script, git work in `land_series`, and the browser.
- **Run only the tests a change can affect.** Select test files from a map generated on `main`, so no list is kept by hand. A test runs when its own file changed, when a file it read changed, or when a directory it listed gained or lost a file. The map need only be right for the base commit, since a test whose reads change must have read a file that changed, and so is selected. Everything runs when the lockfile or `pyproject.toml` changes, when a test file has no entry in the map, or when there is no map.
  - The selection can be another hook beside the shard's, in the root `conftest.py`: `pytest_collection_modifyitems` deselects through `config.hook.pytest_deselected`, so the run reports what it skipped, and `pytest_collection_finish` checks that every collected file has an entry.
  - Recording the reads cannot be done reliably inside one process, because a module imported by an earlier test is not read again by a later one.
  - The map has to be generated on `main` and fetched by the pull request, since a committed generated file would conflict.
  - Reads it cannot see: the target of a symlink (the fixtures link into `docker/`), what a subprocess opens inside itself (the shell scripts the tests drive), and the installed versions of tools and libraries.
  - A per-package list kept by hand lost already.

## Leaning

Time the job on the runner first: if each shard is near 90 seconds there, the job is no longer the longest check of a pull request, and nothing here is worth the risk. If it is not, `-n 6` inside a shard is the next trial, since it is one line. Selection is worth it only if the job is still long after that, because it is the one option with a way to skip a test that should have run; if it is built, a full run on `main` after each merge and on a schedule would catch a miss. Trimming more tests is not worth a series of its own.

## What has to be checked first

- How long each shard takes on the runner, how far apart the two are, and whether the job is now shorter than the Molecule legs it runs beside.
- The spread of one run against another on the runner, from five or more runs of one commit with `-n 4` and `-n 6`, since a single pair cannot show 20 seconds.
- For selection: whether any failure in the history of `main` falls outside what the map would have selected, and what the symlinked fixtures and the scripts the tests run add to the map.
