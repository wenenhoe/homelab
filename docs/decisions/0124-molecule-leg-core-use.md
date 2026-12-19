---
id: ADR-0124
revision: 0
type: adr
title: How many of a runner's cores a Molecule leg in CI uses
short: Molecule leg core use
solution: A leg runs its scenarios four at a time with molecule-test-all.sh -j 4, while the timing run stays one at a time
summary: Whether the Molecule legs of a pull request run scenarios side by side on the runner's cores, and what that does to the timings the shard table is balanced on.
topic: repository-tooling
status: accepted
weight: light
---

# 0124. How many of a runner's cores a Molecule leg in CI uses

## Problem

A `molecule` leg ran its scenarios one at a time on a runner with four cores, so a run took as long as its slowest leg while most of the cores sat idle. Running them side by side shortens the leg, but the shard table is balanced on times taken one at a time, and times taken side by side include contention.

## Context

- A GitHub-hosted runner for a public repository has 4 CPUs, 16 GB of memory and 14 GB of disk. Scenarios share the disk and one Docker daemon.
- Scenario instance names, and the names, networks, directories and ports of helpers a scenario starts on the control node's daemon, are derived per scenario, and [a test](../../ansible/tests/test_molecule_helper_names.py) fails when two collide. Other helpers run inside the scenario's own Docker-in-Docker platform.
- On runners, three repeats of `apt`, `docker`, `host_hardening`, `qemu_guest_agent` and `cd_agent` took 508 to 567 s serial, 329 to 392 s with `-j 2` (1.4× to 1.5×) and 270 to 316 s with `-j 4` (1.8× to 1.9×). One run of `secrets`, `tailscale_node`, `caddy` and `bind9`, 19 scenarios with ten that start a helper on the control node, took 1192 s serial, 723 s with `-j 2` and 502 s with `-j 4` (2.4×). Of 111 scenario runs none failed, and each scenario took 1.0× to 1.5× its serial time side by side.
- A leg is bounded by its longest scenario: `cd_agent`'s `default` at about 200 s, and `bind9`'s `secondary` at about 190 s, whichever way they run.
- `molecule-test-all.sh -j` refuses `MOLECULE_TIMINGS_FILE`, so the timing run in [ADR 0115 (Molecule shard balance)](0115-molecule-shard-balance.md) cannot run side by side.

## Decision

The pull request's `molecule` job runs every leg with `-j 4`. The scheduled timing run stays one scenario at a time, so the table keeps being balanced on times that contention has not touched, and a leg takes less in CI than the sum its table row implies. Coverage is unchanged: each scenario writes its own data file.

## Alternatives considered

- **Leave the legs serial.** Nothing to keep right, and the cores stay idle for a saving of 1.8× or more.
- **`-j` with fewer legs.** Would also save each removed leg's setup, but the table and ADR 0115 would have to describe a leg by something other than a sum of times.
- **Time the legs side by side too.** `-j` refuses to write times because contention makes them depend on what else ran.

## Reconsideration triggers

A scenario that fails side by side on a runner and passes alone; a leg that takes longer than its serial sum; a runner with a different core count; a shard table that is visibly unbalanced for the times CI sees.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | 2026-11-30 | The first solution. | |
