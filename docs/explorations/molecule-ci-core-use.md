---
id: EXP-molecule-ci-core-use
title: "Should a Molecule leg in CI use more than one of its runner's cores?"
type: exploration
status: open
summary: "Whether CI's Molecule legs run scenarios side by side, given what that does to the timings the shard table is balanced on."
topic: repository-tooling
related: [ADR-0115]
---

# Should a Molecule leg in CI use more than one of its runner's cores?

Each `molecule` leg runs its scenarios one at a time on a machine with several cores. [`molecule-test-all.sh -j`](../topics/testing/molecule-testing.md#running-scenarios) can run them side by side, and whether CI should is open: it has run real scenarios on a workstation, untimed, and none on a runner, and the shard table rests on times taken one at a time.

## What bears on it

- A [standard GitHub-hosted Linux runner](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) for a public repository has 4 CPUs, 16 GB of memory and 14 GB of disk. Side by side, scenarios share the disk as well as the cores, and each pulls its images into it.
- A run takes as long as its slowest leg. [Shards](../topics/engineering/ci/pipeline.md#sharded-roles) already split the slow roles across runners.
- The shard table is balanced on [measured times](../topics/testing/molecule-timings.md) of scenarios run one at a time ([ADR 0115](../decisions/0115-keeping-the-molecule-shard-table-balanced/revision-000.md)). Times taken side by side include contention, so the script refuses to write them.
- Scenario instance names are unique across roles. A helper a scenario starts on the control node's daemon is named, networked and published from the scenario, and [a test](../../ansible/tests/test_molecule_helper_names.py) fails when two share one; helpers started inside a scenario's own Docker-in-Docker platform are on a daemon of their own ([`molecule-testing.md`](../topics/testing/molecule-testing.md#running-scenarios)). Most scenarios set `cgroupns_mode: host`, so their systemd containers share the runner's cgroup tree.
- Each scenario writes its own coverage data file, so the [coverage gate](../topics/engineering/ci/gates.md#molecule-coverage-gate) reads the same data either way.
- With `-j`, a failure starts no further scenario of that role, while those already running finish.

## What a cloud session showed

A [cloud session](../topics/engineering/hosted-sessions.md) has 4 cores and 15 GB of memory, like a runner, with one Docker daemon. One run of each, serial against `-j 4`:

| Scenarios | Serial | `-j 4` | Speedup |
| :--- | :--- | :--- | :--- |
| the 7 of `compose` | 948 s | 292 s | 3.2× |
| the 8 of `compose_app`, `bind9` and `caddy` | 885 s | 487 s | 1.8× |

Every scenario passed both ways, the coverage floors held, and the two scenarios of `compose` that fail on purpose failed the same way in both. Free memory stayed above 11 GB, disk use rose by 3 GB to 12 GB, and CPU use peaked at 91% to 94%. The second set is bounded by its longest scenario, `bind9`'s `secondary` at 288 s, which no `-j` shortens.

Across roles that start no helper: `apt`, `docker`, `host_hardening`, `qemu_guest_agent`, `cd_agent` and `tailscale_node` together, three runs with `-j 4` and one serial. Every scenario of the first five passed all three times, and the coverage floors held. The whole `-j 4` run took 437 s, 461 s and 496 s. The serial times of the same scenarios sum to 722 s, so the saving is 1.5× to 1.7×, with the three `tailscale_node` attempts inside the `-j` times and not in the sum. The run is bounded by `cd_agent`'s `default`, 286 s serial and 305 s to 326 s side by side. The other scenarios took 1.0× to 1.9× their serial time side by side, the slowest ratio in the first run, which also pulled images.

`tailscale_node` fails in the cloud session serial and side by side alike, for reasons of the session: the kernel has no `net.ipv6.conf.all.forwarding`, which `client_node` sets in its `prepare.yml`, and `pkgs.tailscale.com` does not resolve for `default` and `drift`. Serial stops the role at `client_node`, so only that scenario failed there. It says nothing about contention.

`secrets`, with the most scenarios, failed four of its ten with `-j 4` while its helpers had fixed names, with errors such as `lookup step-ca-test: no such host`. With helper names per scenario, all ten pass with `-j 4`. A run of the twelve roles that start a helper with `-j 4` passed 25 of 30 scenarios, and the five that failed (`step_ca_cert/default`, `tinyauth/default`, `tinyauth_ca_trust/default`, `lldap_bootstrap/default`, `backup_agent/default`) fail the same way alone.

## Options

- **Leave the legs as they are.** Nothing to build or keep right. The cores stay idle.
- **`-j` within the existing shards.** Shortens the slowest legs if the scenarios do not contend much. The timing run would still measure one at a time, so the table would be balanced on numbers CI no longer runs at.
- **`-j` with fewer legs.** Saves each removed leg's setup too. The table and ADR 0115 would need to describe a leg by something other than a sum of times.

## What a runner showed

[The trial workflow](../../.github/workflows/molecule-parallel-trial.yml) ran on `ubuntu-26.04` runners with 4 CPUs, each repeat serial, then `-j 2`, then `-j 4` on its own runner. The serial run goes first and pulls the images the other two find already there, so the speedups are a little generous. 111 scenario runs, none failed, and every scenario that ran serial also passed side by side.

Roles that start no helper (`apt`, `docker`, `host_hardening`, `qemu_guest_agent`, `cd_agent`; 6 scenarios), three repeats:

| Repeat | Serial | `-j 2` | `-j 4` |
| :--- | ---: | ---: | ---: |
| 1 | 567 s | 372 s (1.52×) | 316 s (1.79×) |
| 2 | 508 s | 329 s (1.54×) | 270 s (1.88×) |
| 3 | 548 s | 392 s (1.40×) | 306 s (1.79×) |

A run is bounded by `cd_agent`'s `default`, 192 s to 224 s serial and 201 s to 237 s with `-j 4`, so `-j 4` saves little beyond `-j 2` once that scenario is the only one left running. The other scenarios took 1.0× to 1.5× their serial time with `-j 4` (`docker` 109 s to 151 s, `host_hardening` 63 s to 94 s, `qemu_guest_agent` 47 s to 65 s in repeat 1).

One mixed run, one repeat, of 19 scenarios: `secrets` (10, which start helpers on the control node's daemon), `tailscale_node` (4), `caddy` (2) and `bind9` (3). Serial took 1192 s, `-j 2` 723 s (1.65×) and `-j 4` 502 s (2.37×). The `-j 4` run is bounded by `bind9`'s `secondary`, 186 s serial and 189 s side by side. `secrets` passed all ten both ways.

## Still to check

- How often scenarios fail only side by side, over many runs. Four runs of three modes, none failed, so nothing here separates a rare failure from none. The mixed run has one repeat.
- Whether the saving on the slowest real leg is large. The default roles above are a made-up leg; a leg of a shard from the [table](../topics/engineering/ci/pipeline.md#sharded-roles) in a pull request that can be thrown away would say it directly.

Answered: scenarios of different roles that share no helper pass side by side on a runner, in all three repeats; a leg of two saves 1.4× to 1.5× and a leg of four 1.8× to 1.9× on the default roles, 2.4× on the mixed run; and `tailscale_node` passes side by side, all four scenarios, which the cloud session could not show.

## Leaning

Time `-j` on a runner, in a leg of a pull request that can be thrown away. The cloud session's saving is large when a leg holds many short scenarios and small when one scenario dominates, so CI follows only if the saving on the slowest leg is large and the runs are as reliable as serial ones.

The trial on a runner is a separate workflow that runs on demand only, not a mode of [`molecule-timings.yml`](../../.github/workflows/molecule-timings.yml). That workflow records serial times into a shared Actions cache that the shard table is balanced on, and `-j` refuses to write times. It has no cache write, and runs a role serial and then with `-j 2` and `-j 4` on one runner, so runner noise cancels out.

The trial workflow is run with the commands in [Timing `-j` on a runner](../topics/testing/molecule-testing.md#timing--j-on-a-runner). The runs so far favour trying `-j` in a thrown-away leg next, since the saving is large where several scenarios of similar length share a leg and bounded by the longest scenario where one dominates.
