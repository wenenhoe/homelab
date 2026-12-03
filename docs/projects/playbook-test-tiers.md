---
id: PROJ-playbook-test-tiers
title: "Playbook Test Tiers"
type: project
status: building
blocked: false
summary: "Write the playbook testing rule, list every playbook with its test tier in a checked registry, test the one-off playbooks with control-node scenarios, and move the playbooks with behaviour of their own into roles."
decision: ADR-0126/0
allowed_paths:
  - ansible/playbooks/**
  - ansible/roles/cleanup/**
  - ansible/roles/volume_maintenance/**
  - ansible/roles/molecule_helpers/**
  - ansible/tests/**
  - tools/ci/gates/playbook_tiers.py
  - tools/tests/ci/gates/test_playbook_tiers.py
  - .config/.pre-commit-config.yaml
  - docs/topics/testing/**
  - docs/topics/engineering/conventions.md
  - docs/topics/engineering/pre-commit.md
  - docs/topics/engineering/ci/gates.md
  - docs/topics/deploy/ansible.md
  - docs/topics/deploy/cleanup.md
  - docs/topics/deploy/volume-maintenance.md
---

# Playbook Test Tiers

Carries out [ADR 0126 (Playbook testing)](../decisions/0126-how-a-playbooks-behaviour-is-tested/revision-000.md): every playbook is named with the layer that tests it, the one-off playbooks get control-node scenarios, and the playbooks with behaviour of their own move into roles. It is staged because the registry check is a tooling change on the stop list, and each move into a role is a change that can fail on its own.

## Scope

- The rule for a playbook's tests in `ansible-tests.md`, the shape of a playbook in `conventions.md`, and the exceptions in `molecule-testing.md`.
- A registry of every file in `ansible/playbooks/` with its tier (roles only, static test, control-node scenario or platform scenario) or its reason for none, and a pre-commit check that fails a playbook missing from it.
- Control-node scenarios for `reset-network` and `restore-minecraft-world`.
- The tasks of `cleanup`, `volume-reset` and `volume-file-rm` moved into roles, each with a scenario.

Not in: `bootstrap-security` and `deploy`, whose tasks are the ordering; counting a playbook's tasks in `molecule_cov`; a table of local runs.

## Decision

[ADR 0126 (Playbook testing)](../decisions/0126-how-a-playbooks-behaviour-is-tested/revision-000.md), revision 0.

## Execution plan

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Registry and check | In progress | `ansible/tests/playbook_tiers.yaml` names each playbook's tier or reason, the `check-playbook-tiers` hook (`tools/ci/gates/playbook_tiers.py`) fails a playbook missing from it, and `ansible-tests.md`'s playbook row, `pre-commit.md` and `gates.md` describe the rule and the hook. |
| 2 | One-off playbooks | Not started | `reset-network` and `restore-minecraft-world` each have a control-node scenario that imports the playbook, with a stub `netplan` on `PATH` for the first and a missing deploy directory for the second, and the registry names them. |
| 3 | `cleanup` into a role | Not started | `cleanup.yaml` calls a role that holds its tasks, the role has scenarios on the layer that fits, and the failed-read behaviour is asserted by one. |
| 4 | Volume playbooks into roles | Not started | `volume-reset.yaml` and `volume-file-rm.yaml` call roles that hold their tasks, each with a scenario, and the registry lists them as roles only. |

Stages 3 and 4 are each one change that moves a playbook without changing what it does: the scenario passes on the role before the playbook is reduced to its calls.

## Acceptance criteria

- [ ] Every file in `ansible/playbooks/` is in `ansible/tests/playbook_tiers.yaml` with a tier or a reason, and the check fails one that is not.
- [ ] `reset-network` and `restore-minecraft-world` are each imported by a scenario, which asserts the side effect or the refusal and not an exit code.
- [ ] `cleanup`, `volume-reset` and `volume-file-rm` hold no tasks of their own beyond their play's hosts, order and calls.
- [ ] `ansible-tests.md`, `conventions.md`, `molecule-testing.md` and `deploy/ansible.md` describe the rule and the registry.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply
without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced. The role names are provisional and the roles may take others; widen the scope in its own change when they do.
- **Must not change:** what a playbook does when run, `bootstrap-security.yaml` and `deploy.yaml`, and `molecule_cov`.
- **Relevant files and interfaces:** `ansible/playbooks/`, `ansible/tests/test_volume_playbooks.py`, `ansible/tests/test_maintenance_reboot.py`, `ansible/roles/molecule_helpers/playbooks/reset_coverage.yml`, `tools/ci/gates/docker_container_rules.py` as the shape of a gate that reads the playbooks.
- **Required checks:** `pre-commit run --all-files`, and every scenario of each role touched run locally with its coverage floor.

## Risks

- A move into a role can change an observable behaviour of a playbook that is run by hand; each stage keeps the playbook's inputs and output as they were.
- The registry check is on the stop list, so stage 1 is read by the maintainer before it is replayed.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
