---
id: ADR-0126
revision: 0
type: adr
title: "How the behaviour of a playbook's tasks is tested"
short: Playbook testing
solution: "The role is the unit for behaviour and the playbook for ordering; a playbook keeps its own tasks only for a short one-off action, each named in a registry with its test or its reason for none"
summary: "Which layer tests a playbook's own tasks, and how a playbook with none is kept from going unnoticed."
topic: repository-tooling
status: approved
weight: light
related: [ADR-0125]
---

# 0126. How the behaviour of a playbook's tasks is tested

## Problem

A role's behaviour is tested at the cheapest layer that can fail, with a coverage floor. A playbook's own tasks have no such layer: some are read as YAML, some run in a CI gate, one is imported by a scenario, and some have no test, so a change such as a failed-read fix to `cleanup.yaml` is checked by hand.

## Context

- `molecule_cov` counts only `<role>/tasks/`, and Molecule jobs follow the changed role, so a playbook's tasks are in no floor and start no scenario.
- Most playbooks only call roles. Eight have tasks of their own, among them `deploy`, `cleanup` and `reset-network`.
- A control-node scenario runs in about 5 s under the standing rules, and its converge can `import_playbook` a playbook, as `secrets/rotate_secret` does.
- A role earns its scenarios by having behaviour, not by how many places call it.
- Run locally as root, `reset-network` and `restore-minecraft-world` change nothing without `netplan` or a confirmation. A check run skips their `command` tasks, so their scenarios are not check runs and use a stub `netplan`.

## Decision

The role is the unit for behaviour and the playbook is the unit for ordering. A playbook holds its hosts, order, tags and guards, covered by a static test or a CI gate. A task with behaviour of its own (a daemon, a changed host or container, idempotence, a rerun after a partial failure) lives in a role. No role is turned back into a playbook and no playbook is swept: one moves into a role when next changed, `cleanup`, `volume-reset` and `volume-file-rm` first. `bootstrap-security` and `deploy` keep their tasks, which are the ordering.

A playbook may keep its own tasks only for a short one-off operator action with no idempotence story, such as `reset-network` and `restore-minecraft-world`. It is tested by a control-node scenario that imports it, in check mode where it can run, or has a stated reason for none.

A check in the shape of `check-flow-list` requires each file in `ansible/playbooks/` to be listed with its tier (roles only, static test, control-node scenario or platform scenario) or its reason for none. The rule goes in `ansible-tests.md`'s playbook row.

## Alternatives considered

- **A table of local runs** with `ansible-playbook` on a local inventory. A control-node scenario does the same in the same seconds, under the coverage and cleanup rules.
- **Count a playbook's tasks in `molecule_cov`.** Needs a second inventory source and a place for the floor: a redesign for a few one-off tasks.
- **Static tests only.** They cannot show a changed task works.
- **Convert single-caller roles back to playbooks.** Most roles have one caller, so a rewrite of that size gains nothing, as [ADR 0125](../0125-how-ansible-roles-and-scenarios-are-shaped/revision-000.md) found for a rebuild.

## Reconsideration triggers

- `molecule_cov` can attribute a playbook's tasks to a floor cheaply, so playbooks may keep their tasks under one.
- Moving one-off actions into roles costs more than their scenarios save.
