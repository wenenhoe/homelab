---
id: ADR-0125
revision: 0
type: adr
title: "How the Ansible roles and their scenarios are shaped so a change is quick"
short: Role and scenario design
solution: "The roles are kept and trimmed where time is measured; new and changed roles declare inputs with argument_specs and write their contract first"
summary: "Whether the roles are rebuilt, redesigned one at a time or only sped up, and what a new or changed role must declare and test."
topic: deployment-platform
status: approved
related: [ADR-0065, ADR-0087, ADR-0115, ADR-0124]
---

# 0125. How the Ansible roles and their scenarios are shaped so a change is quick

## Problem

A change to a role or its scenarios is slow to try, and what a role reads is not written down. Whether to rebuild the roles needs measurements, and a rule for what a new or changed role must declare and test.

## Context

- The 30 roles declare no inputs and eight never assert on one. Scenarios set 180 top-level variables in 19 inventory files, with 90 `no-role-prefix` suppressions, to rebuild what roles read; eight scenarios only see a bad input refused.
- `bind9` written again from a contract, scenarios first, came out about 10% smaller like for like, took the same time, and its contract found nothing the old scenarios had not. Those scenarios pin formats the docs never state.
- A task that reaches a host costs 0.8 to 1.5 seconds in a Molecule instance whatever its module, and `compose` is 60 to 75% of a `bind9` run. The slow scenarios were chains of reruns (`seed_recovery`, 405 s) or a heavy fixture (`backup_agent`, 316 s). What a deploy's tasks cost over SSH is not measured.
- Done on this basis: `seed_recovery` split in three, `compose` trimmed (a no-change `bind9` run 44 to 37 s), `bind9`'s `verify` reruns cut by about 70 s.
- `argument_specs` is checked on the controller in about 0.02 seconds, per entry point (the `tasks_from` name), and names a missing, mistyped or out-of-choice input. It cannot check another host's variables or how two values relate. Tried on a demo role only.
- `ansible-lint` already passes at `profile: production` with no skip list. Its opt-in rule `role-argument-spec` reports the 30 roles with no spec, as warnings when listed in `warn_list`, and `schema[role-arg-spec]` rejects a malformed spec.
- `bind9` has a spec: 16 inputs for `main` and three for `host_records`, the entry point its refusal scenario calls. Its three scenarios pass with the check in place. What it could not hold: the values read from other hosts, which the spec describes in text; an option required only in one mode, since `required_if` is ignored in a role's spec, so a secondary's `dns_primary_address` and the transfer key stay unchecked; and a failure prints the whole spec, which runs long.
- The static call graph is small: 14 role-to-role edges, with `compose` called from 12 places through nine entry points, and `systemd_reload`, `telegram_notify` and `gatus_push` the next most called.

## Decision

The roles are not rebuilt, one at a time or together. Time is cut where it was measured: chains split, redundant tasks and reruns removed.

A new role, and an existing role when it is next changed, declares its inputs in `meta/argument_specs.yml`, one spec per entry point, the inventory-wide names it reads included. Checks needing other hosts' data stay assertions. A refusal that only a missing or mistyped input causes is tested through the spec, not by a scenario.

`ansible-lint` runs at `profile: production`, with `role-argument-spec` enabled and in `warn_list` until the last role has a spec, and then an error.

A test reads every `include_role` and `import_role` and requires, for a role that has specs, one for each entry point named. Specs cannot share fragments, so it also requires a name that several specs declare to keep one type.

A new role lists its contract before its scenarios: bad input, a fresh run, a second run, a rerun after a partial failure, removal, a dependency that is down, check mode. Scenarios assert behavior, not file layout or message text.

## Alternatives considered

- **Rebuild all roles.** One coherent design, and rebuildable hosts allow it. `bind9` showed no gain in time and a small one in size, against relearning what the old comments and refusal scenarios hold, and it collides with open work on the same roles.
- **Rebuild one role at a time.** The same result, repeated for each role.
- **Only speed up the test loop.** Cheap and already done where measured, but it leaves what a role reads unwritten, which is why scenarios rebuild the inventory.
- **A format of our own for relationships between roles.** The call graph can be read from the code and `argument_specs` covers inputs; outputs and play order have no checkable form in Ansible, and one of our own would be code to keep for little.
- **Leave both as they are.** Keeps both complaints.

## Consequences

The conventions do not yet say this. Every role gains a `meta/` file to keep right, and a name read by many roles is declared in each. Over SSH a task may cost less than in an instance, so how far trimming `compose` further pays on a real deploy is open.

## Invariants

- A role's spec lists what the role reads from its caller or the inventory, apart from other hosts' data.
- A check that needs other hosts' data, or a relation between values, stays an assertion; a spec never replaces one.
- Validating a spec sends nothing to a managed host.

## Non-goals

Renaming or prefixing inventory-wide variables. Declaring what a role sets for its callers, or the order of plays. Replacing a scenario that tests behavior.

## Validation

`ansible-lint` at `profile: production` with `role-argument-spec`, which also checks each spec's format; the call-graph and shared-name tests; the count of roles with no spec, which reaches zero before the rule becomes an error.

## Reconsideration triggers

A role whose time is not in `compose`, its fixture or its reruns, so that a rewrite could change it. An SSH measurement that puts a deploy's time in `compose`'s tasks. A change to a fact one role sets for another, or to the order of plays, that breaks a deploy no check caught: outputs and order are left unchecked here, and that breakage is the evidence for writing an exploration into a checkable form.
