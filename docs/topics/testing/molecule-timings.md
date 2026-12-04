# CI Molecule Timings

How the shard table in [`.github/molecule-shards.yml`](../../../.github/molecule-shards.yml) is kept balanced: a scheduled run times the scenarios of the roles that changed, records the numbers, and reports a better table. The table's use in the pipeline is in [CI: PR Checks](../engineering/ci/pipeline.md#sharded-roles); how to cut a scenario's own time (split a chain, drop a rerun another scenario covers) is in [`ansible-tests.md`](ansible-tests.md#scenarios-on-a-platform); the decision is [ADR 0115 (Molecule shard balance)](../../decisions/0115-keeping-the-molecule-shard-table-balanced/revision-000.md).

[`molecule-timings.yml`](../../../.github/workflows/molecule-timings.yml) fires on Wednesday and Saturday at 05:07 UTC and on demand. Its `force` input measures every role. The code is `tools/ci/timing/`, run from `tools/` through `uv run`.

## Running it

To measure every role now, not just the changed ones:

```sh
gh workflow run molecule-timings.yml -f force=true
```

To read a finished run's state and proposal:

```sh
# paste alone; it waits for the run's id
read -r -p 'run id: ' run_id
```

```sh
out=$(mktemp -d) && gh run download "$run_id" -n molecule-timings -D "$out" && ls "$out"
```

To time one role locally:

```sh
# paste alone; it waits for the role's name
read -r -p 'role: ' role
```

```sh
# from ansible/
MOLECULE_TIMINGS_FILE="$(mktemp)" uv run ./scripts/molecule-test-all.sh "$role"
```

## What gets timed

`ci.timing.fingerprint` gives each role a digest of the files its Molecule run reads: its [watch set](../engineering/ci/change-scoping.md#molecule-watch-sets) plus the paths every scenario inherits, as `git ls-files -s` lists them. The digest follows content, so a rebuilt checkout of the same files gives the same one. A role needs timing again when it has no record, its digest differs from the recorded one, or its record is more than 90 days old. `ci.timing.plan` names those roles, and the `plan` job turns them into legs with `ci.scope.molecule_shards`, the same legs a pull request runs. A run on a quiet week names none, so the `measure` job is skipped and only the report runs.

## What is recorded

One JSON file, `state.json`: for each role its digest, the date measured, the seconds each scenario took alone and, once a leg has been run side by side, the seconds each leg took as a whole. It lives in the Actions cache under `molecule-timings-<run id>-<attempt>`, and a run restores the newest entry by that prefix. A restore counts as access, so two runs a week keep it clear of the 7-day eviction. A missing, unreadable or differently versioned file reads as empty, and the run measures every role.

Each leg runs `molecule-test-all.sh` with `MOLECULE_TIMINGS_FILE` set, which writes one tab-separated row per scenario that ran (role, scenario, seconds, result), including a failed one, and uploads it under a name of its own, so the legs' files never replace one another when downloaded. `ci.timing.merge` records a role only when every scenario on disk was timed and passed: a failed scenario's time is the time to the failure, and a partial set would make a shard look faster than it is. A scenario timed twice, or a role the run was meant to time that sent no file, is reported the same way, in the job summary and as a warning. A role it cannot record keeps its old entry, which no longer matches its digest, so the next run takes it again. A leg that fails fails the workflow; the other legs' timings are still recorded.

A leg whose scenarios all passed alone is then run again with `-j 4`, as a pull request runs it, with `MOLECULE_WALL_FILE` set. That writes one row for the whole run (role, scenarios, jobs, seconds, result) to a `.wall` file in the same artifact. `ci.timing.merge` records it as one of the role's `legs`, next to the per-scenario seconds, when the role is recorded. A leg that failed, ran a scenario the role was not timed on alone, or was timed twice is reported and left out; the role is still recorded, since its per-scenario times do not depend on it. Only the whole leg is recorded, not each scenario's time beside the others, which changes with whichever three it ran beside.

## Which tasks are slow

The per-scenario run of each leg has `ansible.posix.profile_tasks` on, so the log of a leg ends each playbook with a TASKS RECAP of its slowest tasks (50 at most, per playbook). `ci.timing.profile` reads that log and puts the 40 slowest tasks of the leg, summed over the playbooks of a scenario, in the job summary under "Slowest tasks". The `-j 4` run leaves the callback off, so a leg's recorded whole time is still the pull request's.

The callback list comes from `MOLECULE_CALLBACKS` in [`.config/molecule/config.yml`](../../../.config/molecule/config.yml), which is `molecule_coverage` when unset. Set it to `molecule_coverage,ansible.posix.profile_tasks` to get the same recap locally, and `PROFILE_TASKS_TASK_OUTPUT_LIMIT` to change how many tasks a recap lists:

```sh
# from ansible/
MOLECULE_CALLBACKS=molecule_coverage,ansible.posix.profile_tasks uv run ./scripts/molecule-test-all.sh "$role" > profile.log
```

```sh
# from tools/
uv run python -m ci.timing.profile ../ansible/profile.log --top 20
```

A recap names the task, not its module, so which of the slow tasks are `apt` installs is read from the names.

## The report

`ci.timing.report` writes a table to the job summary and, when anything should change, `molecule-shards.proposed.yml` to the `molecule-timings` artifact (kept 30 days), next to `state.json`. For each measured role it packs the scenarios longest first into the least loaded shard, in the fewest shards whose slowest leg is estimated to fit the target of 5 minutes a leg, and reports the role when:

- its longest leg is past the target and the new layout shortens it by at least 30 seconds and 10%;
- fewer legs would hold it within the target, which saves about 15 seconds of setup for each leg dropped;
- it has as many legs as it needs and a repack shortens the longest by the same margin.

A role whose slowest scenario alone is over the target is shown with that scenario as the floor: no table gets it lower. When no layout fits, the proposal has the fewest legs that come within the gain margin (30 seconds and 10%) of the best one, so a role held up by that scenario is not split for nothing. The proposal is in the table's own format. A role that would need only one leg is a comment, since the table lists split roles only.

Every recorded leg is also listed with the sum of its scenarios alone, how long it took as a whole at `-j 4` and the ratio of the two, and a changed role shows the longest of its current legs as a whole next to the estimate.

A leg's time is estimated, not read: the larger of its slowest scenario and its scenarios' sum divided by the role's speedup. The speedup is the median of what the role's recorded legs of two or more scenarios gained at `-j 4`, at most the number of scenarios and at least 1. A leg of one scenario is that scenario's time, and a role with no recorded leg is estimated by the sum, as it was timed alone. The recorded whole-leg time of a layout is shown beside the estimate so the two can be checked against each other.

Nothing writes the table. To apply a proposal, change `.github/molecule-shards.yml` in a pull request; `detect-changes` and `test_molecule_shards.py` check that it covers each scenario exactly once.

## Reading the numbers

The per-scenario run takes one scenario at a time, since `-j` refuses to write per-scenario times, while a pull request's leg runs four at once. The estimate above turns the one-at-a-time times into a time at `-j 4`; the recorded whole-leg times show how far it is off. The `-j 4` run follows the one-at-a-time run on the same runner, so its images are already pulled and the whole-leg times, and the speedups taken from them, run optimistic: a single-scenario leg took a median of about 18% less than alone in the first run. Times are the runner's, so a leg's time moves with its load; the 30-second and 10% margins keep a repack from following that noise. A measurement is taken once per digest, not averaged. A change that touches a shared path (the Galaxy requirements, `ansible.cfg`, the coverage callback) changes every digest and so measures every role once.
