# Ansible Tests

Which test a change to a role, filter, playbook or inventory needs, and how a test of each kind is written. Where each kind of fact lives:

| Doc | Holds |
| :--- | :--- |
| This page | Which layer to test at, and how a test at that layer is written. |
| [`conventions.md`](../engineering/conventions.md) | How the code under test is shaped: [filter plugins](../engineering/conventions.md#filter-plugins), [tasks that read state](../engineering/conventions.md#tasks-that-read-state), [role inputs](../engineering/conventions.md#role-inputs), and the [pytest style](../engineering/conventions.md#python-unit-tests) every Python test follows. |
| [`python-tests.md`](python-tests.md) | Which behaviours a Python test covers, when a test is redundant, and how coverage is read: what a filter's or a static test's cases are chosen from. |
| [`molecule-testing.md`](molecule-testing.md) | Running scenarios, the matrix, and every exception to a rule below: [idempotence](molecule-testing.md#idempotence-exceptions), [check mode](molecule-testing.md#scenarios-on-the-control-node), [what a pass does not show](molecule-testing.md#what-a-pass-does-not-show). |
| [`molecule-fixtures.md`](molecule-fixtures.md) | What scenarios share: fixtures, helpers and the Docker-in-Docker platform. |

A rule here that a scenario or a test does not meet is either fixed or listed as an exception in the doc that holds that kind of exception, with its reason. A rule is not waived in a comment alone.

## Pick the cheapest layer that can fail

Ask in this order and stop at the first yes:

| The change | Layer | Cost |
| :--- | :--- | :--- |
| Computes a value, validates the shape of one, or decides between cases from data it is handed | [A filter plugin](#filter-plugins) with a pytest module | Milliseconds |
| States something that must hold across files, such as two pins that agree or a play that starts with a guard | [A static test](#static-tests) over the YAML | Milliseconds |
| Is refused only because an input is missing, mistyped or out of choice | The role's [`argument_specs`](../engineering/conventions.md#role-inputs), with no test of its own | 0.02 s, on the controller |
| Refuses or computes from the control node, the Docker daemon or the role's own variables | [A scenario on the control node](#scenarios-on-the-control-node) | About 5 s |
| Changes a host, a container, a unit or a file the role owns | [A scenario on a platform](#scenarios-on-a-platform) | Up to a minute to start, then about a second a task |
| Is a playbook's own task | [A role](#playbooks), tested by its scenarios; a one-off action that stays in the playbook is [listed with its tier or its reason for none](#playbooks) | As the layer it lands on |

Test a behavior once, at the lowest layer that shows it. A scenario does not repeat the cases of a filter; it proves the role hands the filter its own values, one case for each message. A scenario that asserts what a filter already computes (`varying_cron` pins the thresholds `cron_period_hours` gives) is the exception that needs a reason: here, that the role adds its own buffer to the filter's result.

A new role lists its contract before its scenarios: bad input, a fresh run, a second run, a rerun after a partial failure, removal, a dependency that is down, check mode. Scenarios assert behavior, not file layout or message text.

## Rules shared with Python tests

These hold for a scenario as well as for a pytest module:

- **What gets a test** ([copied values and finished migrations do not](python-tests.md#what-a-test-of-a-decision-covers)). A value the scenario's own fixture sets is not a copy.
- **A check another one already owns is redundant** ([when to remove it](python-tests.md#when-a-test-is-redundant)).
- **A new check is seen to fail**, and a search shows it found something ([how](python-tests.md#building-a-test-and-keeping-the-suite-small)).
- **A check that something is absent from output needs a control.** `not in`, `is not search` and a filtered list of length 0 also pass on empty output, the wrong file or a mistyped pattern. Assert, in the same scenario, that the searched output holds something it should: a line written the way the pattern writes it, or, for a marker the scenario planted itself, a line the file always has.

## Filter plugins

A rule belongs in `ansible/filter_plugins/` when all of these hold:

- It is a function of its arguments: no host, daemon or file is read.
- It has more than one branch, a pattern, a loop or a merge, so it needs cases to be trusted.
- A task would otherwise carry it as a Jinja expression or a chain of `assert` conditions that only a container run could test.

A one-line expression stays in the task. A filter that needs a host or a daemon is a task or a module, not a filter. How a filter is written is in [`conventions.md`](../engineering/conventions.md#filter-plugins).

A filter is tested directly, in `ansible/tests/test_<module>.py`, imported by module name (the filter directory is on pytest's path). The accepted values and each refusal are cases of one parametrized test with an `id`. A refused case is a value of the right type, since a wrong type is the spec's. The role's scenario keeps one case for each message and one that passes, to prove the task hands the filter the role's own values: [`bind9/invalid_host_records`](../../../ansible/roles/bind9/molecule/invalid_host_records/) and [`cd_agent/invalid_input`](../../../ansible/roles/cd_agent/molecule/invalid_input/).

## Static tests

A pytest module under `ansible/tests/` that reads the repo's YAML is for a property no single role's scenarios would notice losing:

- Two files that must agree (`test_opnsense_pin.py`, `test_image_timezone.py`).
- A shape every instance must hold (`test_role_call_specs.py`, `test_secrets_module_no_log.py`, `test_cd_agent_inventory.py`).
- A guard that must come first in a playbook (`test_volume_playbooks.py`, `test_maintenance_reboot.py`).
- A rule of a decision that no single role's tests would notice breaking (`test_resolved_apps_consumers.py`).

It cannot show that a task works. Its docstring names the invariant and what breaks without it, and it reads the real file, not a copy. A scenario that must stand in for production code (the `resolve_apps` call) goes through the one stand-in the test names, so the test can check it against the real definition.

## Scenarios on a platform

The default. A scenario starts the Docker-in-Docker image, converges the role, converges again to check idempotence, then verifies. How to add one is in [`molecule-testing.md`](molecule-testing.md#adding-a-new-scenario). What decides its content:

- **Assert the side effect.** A `StartedAt`, a volume's content, a KV version, never only an exit code ([`AGENTS.md`](../../../AGENTS.md#verification-before-writing-it-down)).
- **A negative path asserts the failed task and a distinctive part of the message** (`ansible_failed_task`, `ansible_failed_result`), not a bare `rescue:`, which cannot tell the expected failure from Docker not being ready. Copy [`restore/molecule/validation_failure/tasks/case.yml`](../../../ansible/roles/restore/molecule/validation_failure/tasks/case.yml).
- **A control matches the message the real refusal prints**, not only a non-zero exit, which a missing archive, binary or directory also gives. A check on a unit that ran and finished (`inactive`) also requires a start time, since a unit that never started is `inactive` too. A fixture built to fail (`cd_agent`'s `cd-agent-fails`) is checked by what its failure triggers, here its successor's output, so its exit status alone is enough.
- **A role is idempotent** unless [it has an exception](molecule-testing.md#idempotence-exceptions). A fixture is idempotent too: setup that rebuilds an archive or a key on every converge leaves the scenario with no idempotence step, so it runs once or checks first.
- **A task that reports `changed` every run is a bug in the role**, not a reason to hide it from the idempotence run. Probe first and act only on drift, as `lldap_bootstrap` does, and add a `side_effect.yml` that breaks the state by hand to show the repair.
- **A read that fails is not an absent value** ([the rule](../engineering/conventions.md#tasks-that-read-state)). Add a scenario that makes the read fail for another reason than the expected one, and check that the run stopped and left what it found alone (`compose/seed_records`, `bind9`'s unreadable zone file).
- **Cover the branches of the contract** a scenario can reach. One it cannot reach is a coverage floor below 100 with its reason in [`gates.md`](../engineering/ci/gates.md#molecule-coverage-gate); a change that merges or splits tasks moves the fraction and the floor with it.
- **Keep the scenario short.** One 376-line verify of nine stages took 405 s and was split in three; stages that remember nothing of earlier ones start from a fresh converge. A verify does not rerun the role for a state the idempotence run or another scenario already covers. Splitting a role's scenarios changes its shards ([`molecule-timings.md`](molecule-timings.md)).
- **Stand the fixture up in `prepare.yml`**, not in `converge.yml`, when the role under test only needs it to exist: the idempotence run repeats `converge.yml` alone, so a fixture built there is built twice. `openbao_cli/default` builds step-ca, OpenBao and its certificate in `prepare.yml`, and its `converge.yml` is the role. A role the fixture runs is then not checked for idempotence by that scenario, so it has its own.
- **Retry what the environment can fail**, not what the role should fail on: a helper's image pull, a call straight after an OpenBao unseal. A retry on a failure the scenario is testing hides it.
- **Split a long verify into `verify_*.yml` files** only when its fixture is too expensive to stand up more than once (`backup_agent`'s `default`).
- **A scenario that runs `ansible-playbook` with tags itself** (`compose`'s `seed_recovery` and `seed_reset_tags` have a `tags_play.yml`) is how a tag scheme is tried at all, since a `converge.yml` calls a role directly and never `deploy.yaml` ([tag wiring](molecule-testing.md#what-molecule-scenarios-cant-catch-tag-wiring)).

## Scenarios on the control node

A scenario needs no platform when every task reads only the control node, the Docker daemon or the role's own variables: the `not_running` guards, input refusals, the derivation of a value from variables, and roles whose every task is `delegate_to: localhost`. It sets `driver: default` with `managed: false` and `ansible_connection: local`, runs in about 5 s, and is the better choice whenever it can fail for the same reason. Which scenarios take this shape, and where one departs from a rule below, is in [`molecule-testing.md`](molecule-testing.md#scenarios-on-the-control-node).

- **It runs in `check_mode`**, so a guard that stopped working cannot let the role change the control node. A refusal names a container no daemon holds. A scenario that cannot run in check mode (the role's probe is a `command`, which check mode skips) points at a path that does not exist, so a broken guard fails at its first real task, which the failed-task assertion rejects, and says why in the exceptions table.
- **It resolves apps through the helper**, with `molecule_helpers_create_stacks_dir: false`, so the stacks directory is not made outside the checkout and a check run does not report it every time.
- **What it writes stays under `/tmp`** and in its `cleanup.yml`. It never writes to the checkout.
- **It has a prepare that resets the coverage data** (`molecule_helpers/playbooks/reset_coverage.yml`) and a `destroy` before it, since Molecule skips `prepare` for an instance it already holds as prepared and a rerun would count the run before it.
- **The failed task proves the refusal came first.** A marker file or a verify playbook that checks nothing ran after it adds nothing.
- **It drops its idempotence step** when every run is a refusal, and is listed in the [exceptions](molecule-testing.md#idempotence-exceptions).

## Playbooks

The role is the unit for behaviour and the playbook is the unit for ordering ([ADR 0126 (Playbook testing)](../../decisions/0126-how-a-playbooks-behaviour-is-tested/revision-000.md)). A playbook holds its hosts, order, tags and guards, which a [static test](#static-tests) or a CI gate covers. A task with behaviour of its own (a daemon, a changed host or container, idempotence, a rerun after a partial failure) is in a role, whatever number of plays call that role.

A playbook may keep its own tasks only for a short one-off operator action with no idempotence story. It is tested by a [scenario on the control node](#scenarios-on-the-control-node) that imports it, or it has a reason for none.

[`playbook_tiers.toml`](../../../ansible/tests/playbook_tiers.toml) lists every file in `ansible/playbooks/` with the layer that tests its own tasks, and the `check-playbook-tiers` hook ([rules](../engineering/ci/gates.md#playbook-tier-rules)) fails a playbook that is missing from it. A new playbook is added to it in the change that adds the playbook.

| Tier | Meaning |
| :--- | :--- |
| `roles-only` | Every task is in a role, so the role's scenarios are its tests. |
| `static` | A pytest module under `ansible/tests/` reads it. |
| `control-node`, `platform` | A scenario imports it, on the control node or a platform. |
| `gate` | A CI job runs it. |
| `none` | Nothing tests its own tasks, and the entry says why. |

## What stays untested, and says so

A role with no scenario (`fwupd`, `opnsense_gateway`, `telegram_topic_pins`, the library roles) is named in the [matrix](molecule-testing.md#scenario-matrix) with its reason: it needs hardware or a gateway API, runs only on the control node, or is covered through the roles that include it. A limit on what a pass shows (a stub client, a stand-in for a cloud) is in [What a pass does not show](molecule-testing.md#what-a-pass-does-not-show). A new such case is added to those tables in the same change.

## Where a test goes

| What it tests | File |
| :--- | :--- |
| A filter's cases | `ansible/tests/test_<filter module>.py` |
| An invariant across roles, playbooks or inventory | `ansible/tests/test_<subject>.py`, beside the ones above |
| A module under a role's `library/` or `module_utils/` | `ansible/tests/test_<module>.py`, with the doubles in [ADR 0070](../../decisions/0070-what-a-unit-tests-doubles-are-bound-to/revision-000.md) |
| A role's behavior | `ansible/roles/<role>/molecule/<scenario>/` |
| Which layer tests a playbook | `ansible/tests/playbook_tiers.toml` |
| What several scenarios share | `ansible/roles/molecule_helpers/`, never a copy ([`molecule-fixtures.md`](molecule-fixtures.md)) |
