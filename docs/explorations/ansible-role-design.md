---
id: EXP-ansible-role-design
title: "How should the Ansible roles and their scenarios be designed so that they are quicker to change?"
type: exploration
status: open
summary: "Whether to rebuild the roles from scratch, redesign them one at a time or only speed up the test loop, and how tests would come first."
topic: deployment-platform
related: [ADR-0065, ADR-0087]
---

# How should the Ansible roles and their scenarios be designed so that they are quicker to change?

The roles and their Molecule scenarios were mostly written without running them
while writing: a change was tried in CI or on the maintainer's setup, and the
result carried back. A session that runs Molecule changes that, and raises
whether the roles should be designed again, up to a rebuild from scratch. What
hurts is slow iteration and untidy design. Confidence in what the roles do is
not the complaint, since the scenarios cover them. It cannot be answered yet:
where the time of a change goes is not measured, and nothing shows how much a
rebuilt role would gain.

## What bears on it

### The roles today

- There are about 30 roles besides `molecule_helpers`, and their scenario files
  hold more than twice as many lines as the role code. [Task coverage
  floors](../topics/testing/molecule-testing.md#coverage) show which tasks ran,
  not what was asserted about them.
- No role declares its inputs with `argument_specs`. Several name many inventory
  variables directly (`backup_agent`, `cloud_sync` and `bind9` most), so a
  scenario has to rebuild that inventory state for itself, such as
  `resolved_apps`.
- `compose` is a library with several entry points that other roles call one by
  one, so its interface constrains the design of its callers.
- About a quarter of the lines in the roles' task files are comments, many of
  them recording a tool quirk or an ordering trap that a new implementation
  would have to learn again.
- Scenarios call a role directly and never through `deploy.yaml`
  ([tag wiring](../topics/testing/molecule-testing.md#what-molecule-scenarios-cant-catch-tag-wiring)),
  so the wiring between roles is outside them.
- Role paths are named by CI scoping, the shard table, the coverage floors and
  the docs, so a rename or a new layout reaches beyond the roles.

### What is settled

- Hosts can be rebuilt from scratch, so a new design need not converge on what a
  host runs now. Persistent data still comes back by restore, so a change to a
  volume's name or layout has to be carried through backup and restore.
- Every scenario passes on the maintainer's setup. Existing scenarios can
  therefore judge a new implementation, as far as its interface lets them run.
- A [cloud session](../topics/engineering/hosted-sessions.md) does not yet run
  every scenario successfully,
  so a session cannot try every role before delivering it.

### Iteration time

- A full `molecule test` is a slow inner loop: the scenarios of `compose` alone
  take many minutes one at a time.
- A new design does not by itself make a scenario faster. Faster layers exist or
  could: pytest for logic moved into filters and modules, `argument_specs` for
  input checks, `molecule converge` and `verify` on a kept instance while
  working, and the full sequence before delivery.
- One measured run of `bind9`'s `default` scenario in a cloud session took
  about 290 seconds. Instance creation and teardown took about 20 seconds,
  `prepare` 24, `converge` 67, `idempotence` 37 and `verify` 137, nearly half
  of the run. `verify` runs the role again several times to check reruns, so
  the time is the role's own converge repeated, and not the checks or image
  pulls. A kept instance with `converge` and `verify` would skip only the 45
  seconds around them; a faster role or a verify that reruns less is where the
  rest is.
- A forced run of [`molecule-timings.yml`](../../.github/workflows/molecule-timings.yml)
  timed 70 scenarios of 30 roles, 7,363 seconds in all, median 82 and every one
  passing. The shortest take 40 to 55 seconds, which is the cost of an instance,
  its preparation and one converge. Five scenarios take over 230 seconds each:
  `compose` `seed_recovery` (405), `backup_agent` `default` (316), `bind9`
  `secondary` (270), `compose` `restart_after` (251) and `openbao`
  `data_chown` (234). `compose` alone is 1,507 seconds, a fifth of the total, and
  its two legs took 392 and 463 seconds side by side, past the 5 minute target.
- The heavy scenarios are heavy for different reasons. `seed_recovery` is a chain
  of about nine stages in one 376-line `verify`, each running the role again, and
  later stages set their own state up, so most could start from a fresh
  converge. `backup_agent` `default` has a fixture of five apps, a real SeaweedFS
  and cron-driven backups: in a cloud session its first converge took 162
  seconds and the idempotence run 113, with `Ensure volumes exist` costing about
  6 seconds for each app and `compose` tasks as a whole most of it. `bind9`
  `secondary` needs two instances and two health waits of up to 150 seconds, so
  its halves cannot run apart. `openbao` `data_chown` has only a 49-line
  `verify` and is heavy in its converge, which starts OpenBao and runs
  `step_ca_client`.
- Splitting a scenario pays the fixed cost of about 50 seconds again for each
  part. `seed_recovery` is now three scenarios sharing one fixture. In a cloud
  session, which runs about a third slower than CI, they took 310, 261 and 248
  seconds one at a time, about 820 where the one took roughly 550: the longest
  scenario falls by about a third and the work in all rises by about half. Whether
  the three `compose` legs come in under the target is for the next forced
  timing run. For `backup_agent` the scenario's own comment says the fixture is
  too costly to repeat, and it holds: in a cloud session its converge took 162
  seconds and its idempotence run 113 of about 330, so the verify is the small part, and
  the checks that look separable are not. The freshness check reads the backups the
  cron-driven run uploaded, so it needs the S3 target; the rendering, volume-read and
  start of the freshness checks took about 30 seconds together, and the proxy rules
  were not run. A split would pay the 160 second
  converge again for each part, so it is not worth doing. Its time is in the
  fixture and in what `compose` does for each of its five apps.
- `backup_agent` `default` cannot finish in a cloud session: the Docker socket
  proxy's HAProxy binds `[::]:2375`, the session's kernel has no IPv6, so the
  proxy restarts in a loop. The idempotence run then reports `Deploy backup-agent`
  as changed, probably for that reason, and verify stops at its first exec into
  the proxy.
- Task by task, `bind9`'s `default` converge in a cloud session took 72 seconds
  and `compose` held 45 of them; a run with nothing to change took 40, `compose`
  30. Setting up its four volumes took about 20 seconds either way, 5 seconds
  for each, and working out what was staged took 8. A task costs 1 to 1.5 seconds
  in a Molecule instance and `ensure_volume.yaml` runs five or six for each
  volume. A deploy on a real host pays a task's cost too, over SSH, for every
  volume of every app; that is not measured.
- `ensure_volume.yaml` and `seed_state.yaml` were then trimmed: a volume that
  exists is no longer sent to `docker_volume`, `init.yaml` lists the host's volumes
  in one call where each volume had its own, and the seed record's directory is
  made only for a volume with no record. A run of `bind9`'s `default` with nothing
  to change fell from about 44 to 37 seconds (three runs each, taken alternately on
  one instance), 8 of which are the run's fixed start. Timed with `profile_tasks`,
  that run is 30 seconds of about 25 tasks that reach the host, each costing 0.8 to
  1.5 seconds whatever module it is: a `docker_volume_info` took 1.3, a `slurp` 0.9
  and a `file` 1.0. What a change saves is therefore the tasks it removes, and
  swapping `seed_state.yaml`'s `docker_volume_info` for a `docker volume inspect`
  command, which prints the same creation time, saved nothing in three runs each.
  What a no-change run of `compose` still sends to the host: about 20 tasks, three
  of them for each seeded volume's state, and the rest per app.
- The per-app tasks of `compose` were read against a no-change run of one app
  with one volume and a few configs, which took 25 seconds: 14 tasks reach the host
  for about 21 seconds of it. They are one per concern (app directories, the
  volume list, rendering each config, the compose file, the three reads of a
  volume's seed state, the mounted-file label, the pull, `up`, the pending-restart
  look), and none of them repeats another. What could go: the pull folded into
  `up` through the module's `pull` option, about 2 seconds an app, at the price of
  deciding by hand when `--tags infra` pulls; the three seed-state reads made one
  task on the host, about 2 seconds a volume, which needs a module of our own; and
  the staging-directory loop made one task per directory, which would save 2 tasks
  of the 18 config and script items the catalog has. A change that removes much
  more has to send the whole no-change check to the host in one task. How much that
  is worth on a real host over SSH is not measured.
- `verify` was trimmed for `bind9`: `default` no longer runs the role a third time
  with nothing to change, which the idempotence run and `compose`'s `seed_recovery`
  already cover, and `secondary` converges only the primary again, since the check is
  that a change reaches the secondary by transfer. On a fresh instance each, `default`'s
  `verify` fell from 133 to 95 seconds and `secondary`'s from 117 to 83. The full
  sequence of `secondary` could not be run afterwards in the session, as the Ubuntu
  archive answered 503, so its coverage floor and idempotence run are CI's to show.
- CI already runs a leg's scenarios side by side ([ADR 0124 (Molecule leg core use)](../decisions/0124-molecule-leg-core-use/revision-000.md)), and `molecule-test-all.sh -j` does it locally.

### Tests first

- Writing scenarios first helps only if they say what the role must do from
  somewhere other than the implementation. One author writing both can put the
  same wrong assumption in each, so a short contract per role would be written
  and reviewed before either: bad input, a fresh run, a second run, a rerun after
  a partial failure, removal of something no longer declared, a dependency that
  is down, and check mode.
- Running a role does not find a case nobody asked about. The contract is where
  those cases are asked.
- A test written first has to be seen to fail for the expected reason, as
  [negative-path scenarios](../topics/testing/molecule-testing.md#writing-assertions)
  already require of their assertions.

### The bind9 experiment

`bind9` was rebuilt as a second role beside the first, with the contract written
from `docs/topics/services/bind9.md` and a scenario of it before the role. The role
reads the same inventory and calls the same `compose` entry points. The
independence the experiment asked for did not hold: the session had read the
scenarios' task names and saw some of the old role's error text while running it,
and one author wrote contract and role.

- **Size.** The new role is 353 lines against 557, and 306 lines of code against
  391 once comments and blanks are left out. That is the new role before it has
  what the old one does and it lacks: the `infra` and `images` tags (about 19
  tag blocks in the old role), IPv6 listening off, `allow-update { none; }` per
  zone, `session-keyfile none`, staged files owned by `bind`, and the old SOA's
  `ns1.<zone>` name and 3 hour refresh, which the new one changed to the host's
  name and 1 hour by mistake. With those back it would be about 10% smaller. What
  it did drop for good: a separate stat and read of `daemon.json`, a container run
  to change the records volume's owner (a `file` task does it), three tasks of
  candidate and live zone text compared with the serial stripped, and the key/value
  shape of the zone list. Its comments are 20 lines against 79, and most of what
  the old ones say, such as the port 53 order, it had to find out again. Its
  contract scenario is 491 lines; the old three are 1,037.
- **Speed.** The old scenarios took 332, 40 and 431 seconds against the new role's
  325, 38 and 435. The contract scenario took 503, 340 of them in `verify`, which
  runs the role 12 times. The role's own cost is `compose`'s, so a new role does
  not change it. A kept instance with `converge` took about 75 seconds against
  about 8 minutes for a full test, and the role took nine runs of either to settle.
- **The contract caught no defect of the role.** It passed against both roles on
  its first run, check mode included. What failed the first draft was the
  converge (port 53 held by `systemd-resolved`, so its stub listener has to be
  off before the stack starts) and the old
  scenarios (a `bind` user missing on the host, and a case-sensitive comparison of
  a generated host name with a static one).
- **The old scenarios pin more than behavior.** Of the changes they needed, two
  were behavior (the `bind` user the docs name as the key's owner, and names that
  compare without case), and the rest were formats the docs do not state: the staged tree's layout (`zones/db.<zone>`), the setting
  living in `/etc/systemd/resolved.conf`, the quoted key in `allow-transfer`, a
  named `primaries "primary"` list, one message naming every refused host, and a
  task entry point `host_records` that the `invalid_host_records` scenario calls
  with the role's own variables. The last had to be adapted to the new role's
  interface. A role designed again therefore has to be written against them, or
  they are rewritten as behavior.
- **A gap in both.** The docs say rendering and deploy are taggable apart
  (`--tags infra`, `--tags images`). The new role does not do it and neither the
  contract nor the old scenarios would show it.
- **The files** are not in the repository.

### Still to check

- Where the time of one change goes beyond one scenario's phases, which are
  measured for `bind9` above: CI, and the rounds between a session and the
  maintainer. The phases of `compose` and of a scenario that pulls images are
  not measured.
- Why the scenarios that fail in a cloud session do so.
- Whether Molecule's [ansible-native
  configuration](https://docs.ansible.com/projects/molecule/ansible-native/)
  would cut the repetition in `molecule.yml` or the time of a run. The
  [driver and platforms style](https://docs.ansible.com/projects/molecule/pre-ansible-native/)
  in use is kept for compatibility.
- What the restore path needs from any volume a new design would rename.

## Options

- **Rebuild all roles from scratch.** One coherent design, and rebuildable hosts
  make it possible. It relearns what the comments and refusal scenarios hold,
  collides with open work on the same roles (such as the move to bind-mounted
  config files in `compose` and `caddy`), and its gain is unknown until late.
- **Agree a standard and migrate role by role.** The standard would cover
  declared inputs per entry point, inventory read at the edges, shared scenario
  scaffolding and the test layers. Existing scenarios guard each step. Old and
  new styles live side by side for a long time.
- **Rebuild one role as an experiment, then choose between the two above.** The
  role is written from its contract, tests first, by a session that does not
  read the old implementation or its history, and may be thrown away. It is
  judged on whether it passes the old scenarios, adapted only for its interface,
  which known cases it missed, whether it is simpler, and how long an iteration
  took. `bind9` is a candidate: it has a history of fixes and three scenarios,
  and has passed in a cloud session. It calls `compose`, so the experiment says
  little about the shared library's own design.
- **Only speed up the test loop.** The cheapest answer to slow iteration, with
  no migration. It leaves the design as it is.
- **Leave both as they are.** Nothing to build. Both complaints stay.

New roles can follow the contract and tests-first approach under any of these,
since they have nothing to migrate.

## Leaning

The experiment shows a role about a tenth smaller like for like, the same time, and
a contract that found nothing the old scenarios had not, so a rebuild's gain is
small and not in iteration time. The time is in `compose`, in `verify` scenarios
that run a role many times, and in a fixture's converge. `compose` has been trimmed
once, for about 8 seconds a run; its per-app tasks are one per concern, so a further
gain needs a check that goes to the host in one task, which is a design and not a
trim, and is worth measuring over SSH first. Meanwhile the standard and the test
loop (`verify` reruns, `argument_specs`, a kept instance while working) cost
little and are not blocked by it. A rebuild of everything at once would need a role
where the fixture and the library are not the cost.
