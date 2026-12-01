---
id: PROJ-ansible-role-inputs
title: "Ansible role inputs"
type: project
status: not-started
plan: draft
blocked: false
summary: "Every role declares its inputs with argument_specs, checked by ansible-lint and by two tests of the call graph and the shared names."
decision: ADR-0125/0
---

# Ansible role inputs

Declaring the inputs of 30 roles is one change per group of roles, since each spec is read against the role's scenarios and a role reached through several entry points needs one spec for each.

## Scope

Each role gets `meta/argument_specs.yml` with a spec per entry point: the call graph is read from the code, the shared names are declared in each role that reads them, and `ansible-lint` stops warning about a role with no spec. Not in this project: renaming inventory variables, declaring what a role sets for its callers, or any change to a role's tasks.

## Decision

[ADR 0125 (Role and scenario design)](../decisions/0125-how-ansible-roles-and-scenarios-are-shaped/revision-000.md). Its open assumption, that a spec for an existing role lists its inventory inputs without the cross-host ones, is settled there by writing the `bind9` spec before this project is confirmed.

## Execution plan

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | The call-graph and shared-name tests, and specs for `compose`'s nine entry points | Not started | Both tests run in CI; `compose` has a spec for each entry point any role or playbook calls |
| 2 | Specs for the roles the others call: `systemd_reload`, `telegram_notify`, `gatus_push`, `step_ca_cert`, `docker`, `host_hardening` | Not started | Each has a spec; the shared-name test passes with them |
| 3 | Specs for the roles that read other hosts' data: `bind9`, `restore_discovery`, `cloud_sync`, `secrets`, `backup_agent` | Not started | Each has a spec, and the checks on other hosts' data remain assertions |
| 4 | Specs for the remaining roles | Not started | `ansible-lint` reports no `role-argument-spec` warning |
| 5 | `role-argument-spec` becomes an error and the conventions say what a role declares | Not started | The rule is out of `warn_list`; `conventions.md` names the spec and the contract |

## Acceptance criteria

- [ ] Every role with a call from another role or a playbook has a spec for each entry point named.
- [ ] `ansible-lint` at `profile: production` passes with `role-argument-spec` as an error.
- [ ] No scenario exists only to see a missing or mistyped input refused.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply
without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter once set; the specs, the two tests, the lint config and the conventions.
- **Must not change:** a role's tasks, defaults or templates, and inventory variable names.
- **Relevant files and interfaces:** `ansible/roles/*/meta/`, `.config/.ansible-lint`, `docs/topics/engineering/conventions.md`.
- **Required checks:** `pre-commit run --all-files`, and the scenarios of each role a spec was written for.

## Risks

- A name several roles read has to be declared in each spec and kept alike by the shared-name test; the inventory may hold names that differ in type between roles.
- A spec checks the variables visible to the role, so a scenario that set a value only in a play's `vars` may need that value moved or declared.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
