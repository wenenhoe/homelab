---
id: PROJ-check-suite-trim
title: "Check Suite Trim"
type: project
status: building
blocked: false
allowed_paths:
  - tools/doc_scripts/check_doc_drift.py
  - tools/tests/doc_scripts/**
  - tools/land_series/**
  - tools/tests/land_series/**
  - tools/tests/ci/gates/test_playbook_tiers.py
  - tools/tests/ci/test_renovate_release_age.py
  - tools/tests/ci/test_renovate_caddy_module.py
  - docs/topics/engineering/ci/scheduled-jobs.md
  - docs/topics/engineering/hosted-sessions.md
  - docs/topics/documentation/doc-checks.md
summary: "Remove one duplicate test, merge two constant-pinning tests, add the one check a script can decide and run the Mermaid render in the landing replay."
---

# Check Suite Trim

Applies [what a check must earn](../topics/engineering/conventions.md#what-a-check-must-earn) to the checks outside the decision-record machinery. The audit found the suite mostly sound, so the work is small: three independent changes, each its own pull request.

## Scope

The playbook-tiers test, the Renovate release-age and Caddy-module tests, the scheduled-jobs table and the landing replay's job list. Not in scope: the decision-record checks, the reliance, size, added-stage and active-project warnings, and any hook placement (the hooks that run on every commit take about 12 seconds together, so none moves to CI).

## Decision

No decision is needed. The test is a convention.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Schedule table check | Not started | `check_doc_drift` fails when a workflow with a `schedule` trigger has no row in the scheduled-jobs table, a row names no such workflow, or a row's cron differs from the workflow's; the line saying no check compares them is gone |
| 2 | Duplicate and constant-pinning tests | Not started | `test_the_real_registry_covers_every_playbook` is gone, the two release-age tests that only pin `3 days` are one test, and the Caddy-module test states what breaks without it |
| 3 | Mermaid render in the replay | In progress | `land_series.jobs` has a `mermaid-check` job behind the `mermaid_check` filter, once per series, reporting itself not run when Docker is absent; the hosted-session page no longer says the check has not been tried there |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] A workflow's cron changed without its row, or a row left after its workflow loses its trigger, fails the drift check, verified by a test with a control.
- [ ] A series that breaks a Mermaid block fails the replay before landing.
- [ ] The suite still runs every rule the removed test's hook runs, since the hook is unchanged.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply
without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, set when building starts.
- **Must not change:** a hook, a gate or a decision record.
- **Relevant files and interfaces:** `tools/doc_scripts/check_doc_drift.py`, `tools/land_series/jobs.py`, `tools/land_series/__main__.py`, `tools/tests/ci/gates/test_playbook_tiers.py`, `tools/tests/ci/test_renovate_release_age.py`, `tools/tests/ci/test_renovate_caddy_module.py`, `docs/topics/engineering/ci/scheduled-jobs.md`, `docs/topics/engineering/hosted-sessions.md`. Each of the tools paths is on the stop list.
- **Required checks:** `pre-commit run --all-files`, the Python unit tests, and `python3 -m doc_scripts.check_mermaid` from `tools/`.

## Open items

- Two topic docs outside `allowed_paths` still describe the replay's job list as three jobs: `docs/topics/engineering/landing-a-series.md` (the paragraph and table under "CI jobs in the replay") and `docs/topics/engineering/checks-without-docker.md` (the `shell-tests`, `doc-site`, `release-checksums` row, and the Mermaid render row). Widening `allowed_paths` to them is its own change; the stage and the project close after it.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
