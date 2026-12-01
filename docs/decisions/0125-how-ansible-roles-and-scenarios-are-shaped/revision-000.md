---
id: ADR-0125
revision: 0
type: adr
title: "How the Ansible roles and their scenarios are shaped so a change is quick"
short: Role and scenario design
solution: "The roles are kept and trimmed where time is measured; new and changed roles declare inputs with argument_specs and write their contract first"
summary: "Whether the roles are rebuilt, redesigned one at a time or only sped up, and what a new or changed role must declare and test."
topic: deployment-platform
status: working
weight: light
related: [ADR-0065, ADR-0087, ADR-0115, ADR-0124]
---

# 0125. How the Ansible roles and their scenarios are shaped so a change is quick

## Problem

A change to a role or its scenarios is slow to try, and what a role reads is not written down. Whether to rebuild the roles needs measurements.

## Context

- The 30 roles declare no inputs and eight never assert on one. Scenarios set 180 top-level variables in 19 inventory files, with 90 `no-role-prefix` suppressions, to rebuild what roles read; eight only see a bad input refused.
- `bind9` written again from a contract, scenarios first, came out about 10% smaller like for like, took the same time, and its contract found nothing the old scenarios had not. Those scenarios pin formats the docs never state.
- A task that reaches a host costs 0.8 to 1.5 seconds in a Molecule instance whatever its module, and `compose` is 60 to 75% of a `bind9` run. The slow scenarios were chains of reruns (`seed_recovery`, 405 s) or a heavy fixture (`backup_agent`, 316 s).
- `argument_specs` is checked on the controller in about 0.02 seconds, per entry point, and names a missing, mistyped or out-of-choice input. It cannot check other hosts' variables or how values relate. Tried on a demo role only.

## Decision

The roles are not rebuilt. Time is cut where it was measured: chains split, redundant tasks and reruns removed.

A new role, and an existing role when it is next changed, declares its inputs in `meta/argument_specs.yml`, one spec per entry point, inventory-wide names included. Checks needing other hosts' data stay assertions. A refusal only a missing or mistyped input causes is tested through the spec, not a scenario.

A test reads every `include_role` and `import_role` and requires, for a role that has specs, one for each entry point named. Specs cannot share fragments, so it also requires a name several specs declare to keep one type.

A new role lists its contract before its scenarios: bad input, a fresh run, a second run, a rerun after a partial failure, removal, a dependency that is down, check mode. Scenarios assert behavior, not file layout or message text.

## Alternatives considered

- **Rebuild all roles, or one at a time.** `bind9` showed no gain in time and a small one in size, against relearning what the old comments and scenarios hold.
- **Only speed up the test loop.** Leaves what a role reads unwritten, which is why scenarios rebuild the inventory.
- **Leave both as they are.** Keeps both.

## Assumptions

- **Claim:** a spec for an existing role lists its inventory inputs without needing cross-host ones.
  **Breaks if wrong:** the specs cover little and asserts do the work.
  **Checked by:** the spec of the next role changed, `bind9` likely.

## Consequences

The conventions do not yet say this.

## Reconsideration triggers

A role whose time is not in `compose`, its fixture or its reruns. An SSH measurement putting a deploy's time in `compose`'s tasks.
