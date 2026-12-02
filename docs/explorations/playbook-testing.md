---
id: EXP-playbook-testing
title: "How should a playbook's behaviour be tested?"
type: exploration
status: open
summary: "Playbooks are checked three different ways and some by none. Which mechanism, if any, should be the standard, and how would a new playbook be held to it?"
topic: repository-tooling
related: [ADR-0064]
---

# How should a playbook's behaviour be tested?

Roles have one way of being tested, a Molecule scenario with a coverage floor. Playbooks have none that applies to all of them: some are read as YAML, three run for real in CI jobs, one runs inside a Molecule scenario, and some are named by no test at all. A change to a playbook's own tasks, such as the failed-read fixes to `cleanup.yaml` and `reset-network.yaml`, can only be checked by running it by hand. The question is whether to name a mechanism and a rule for choosing it, and what that would cost.

## What bears on it

What exists, from the files under `ansible/tests`, `tools/ci/gates`, `ansible/roles/*/molecule` and the CI workflows:

- **Static YAML tests.** `ansible/tests` reads a playbook and asserts its shape: `test_volume_playbooks.py` pins that the play that changes a volume starts with a one-host assert, and `test_bootstrap_security.py` pins the stage tags and the tasks shared with `deploy.yaml`. They run in seconds and catch a removed guard. They do not run a task.
- **Real runs in CI gates.** The `deploy-ordering-check` job runs `deploy.yaml` with tags that match nothing, then `bootstrap-secrets.yaml` and `restore.yaml` against a missing archive, on a purpose-built inventory of local connections, and [`deploy_ordering.py`](../../tools/ci/gates/deploy_ordering.py) turns the exit code and log into a verdict. The `compose-boot-test` job runs `ci_boot_test.yaml` the same way. Each has its own inventory and its own change filter in [`change-scoping.md`](../topics/engineering/ci/change-scoping.md).
- **One playbook inside Molecule.** `secrets/molecule/rotate_secret/converge.yml` runs `playbooks/rotate-secret.yaml` with `import_playbook`, so a playbook can be a scenario's converge step.
- **No test names** `network-infra`, `pin-telegram-topics`, `reset-network` or `restore-discovery-setup` (a search of `ansible/tests`, `tools/tests`, `tools/ci` and the workflows for the file name). `cleanup`, `maintenance`, `volume-reset` and `volume-file-rm` are each named by one or two files in those places.
- **Molecule's coverage tooling is per role.** [`molecule_cov`](../../ansible/molecule-coverage/molecule_cov/inventory.py) enumerates the tasks under `<role>/tasks/`, so the tasks of a playbook are in no floor, and a scenario that imports a playbook counts only the role tasks it reaches. The Molecule jobs are chosen by which role changed, so a change to a playbook alone starts none of them.
- **A playbook run on a local inventory works for the controller-side ones.** Run by hand this session, `reset-network.yaml` against one local host (no `netplan` installed) finished with nothing changed and its apply skipped, and `cleanup.yaml`, started at its first real task, passed with Docker reachable and failed at `docker compose ls` with `DOCKER_HOST` pointing at a socket that is not there. Neither needed a platform or a second container.

Still to check:

- How many of the untested playbooks can run on a local connection without changing the machine that runs the test. `reset-network` ran `netplan apply` only where `netplan` exists, so a runner that has it needs a guard.
- Whether `deploy-ordering-check`'s verdict code ([`classify_restore`](../../tools/ci/gates/deploy_ordering.py)) generalises to a table of cases, or is shaped around the one regression it was written for.
- Whether `molecule_cov` could attribute a playbook's own tasks to a floor without a redesign, or whether a playbook would stay outside coverage.

## Options

- **Static tests only (today).** Cheapest and already in the Python suite. It cannot show a changed task works, and it leaves the four untouched playbooks as they are.
- **A table of local runs.** One module runs each listed playbook with `ansible-playbook` against a local inventory and checks the exit code and a line of the log, as `deploy_ordering.py` does for restore. A case is a row (playbook, inventory, extra variables or environment, the verdict expected). It needs no platform, so a case takes seconds, and it covers a failure by pointing the playbook at a missing socket or archive. It reaches only what a local connection can: it cannot show a change on a managed host, and a playbook that changes the runner needs a guard. It would absorb `deploy_ordering.py` and `ci_boot_test` only if their verdicts fit the table, which is the second open check.
- **Molecule scenarios for playbooks.** A scenario on the Docker-in-Docker image whose converge imports the playbook, as `rotate_secret` does. It suits a playbook that needs a daemon or a real host, such as `volume-reset`, `maintenance` and `restore`, and it reuses the sharding and the helpers. A scenario belongs to a role today, so a playbook's scenario would live under a role it mostly uses or need a home of its own, and a playbook's tasks stay out of every floor until `molecule_cov` changes. A platform costs up to a minute where a local run costs seconds.
- **A registry check, on top of any of these.** A pre-commit check, in the shape of `check-flow-list` and `check-app-catalog`, that every file in `ansible/playbooks/` is listed with the tier that tests it (static, local run or Molecule) or with a reason it has none. It does not test anything itself. It stops a new playbook from having no test unnoticed, and it is the only option here that holds the rule in place. It needs a place to keep the list and a rule for when "none" is accepted.

## Leaning

A table of local runs for the controller-side playbooks, Molecule for the few that need a daemon or a host, static tests kept for guards, and a registry check so that each playbook names its tier. The local-run table is the smallest step that tests what the two failed-read fixes changed, and it reuses the verdict approach `deploy_ordering.py` already proves. What would change it: if the table's verdicts turn out to be as specific to one regression as `classify_restore` is, then each case would be a module of its own and the table would not be worth having, which leaves Molecule for everything that needs more than a static test. If `molecule_cov` can count a playbook's tasks cheaply, Molecule becomes the better single mechanism and the table is not needed.
