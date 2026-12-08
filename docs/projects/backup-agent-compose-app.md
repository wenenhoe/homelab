---
id: PROJ-backup-agent-compose-app
title: "Backup Agent As A Compose App"
type: project
status: building
blocked: false
summary: "Move the backup agent's compose file under docker/, declare the agent in each backup host's compose_apps, and deploy it through the compose role as a self-managed app."
decision: ADR-0088/0
sweep_terms:
  - compose_cleanup_exclude
  - backup_agent_files_checksum
  - docker-api-rules.cfg
super_project: compose-stack-files
allowed_paths:
  - docker/backup-agent/**
  - ansible/roles/backup_agent/**
  - ansible/roles/compose/defaults/main.yaml
  - ansible/roles/compose_app/tasks/main.yaml
  - ansible/roles/compose_app/meta/argument_specs.yml
  - ansible/inventory/group_vars/all/app_catalog.yaml
  - ansible/inventory/group_vars/all/main.yaml
  - ansible/inventory/host_vars/*.yaml
  - ansible/playbooks/cleanup.yaml
  - tools/ci/gates/app_catalog_rules.py
  - tools/tests/ci/gates/test_app_catalog_rules.py
  - tools/ci/gates/compose_hardening_rules.py
  - tools/tests/ci/gates/test_compose_hardening_rules.py
  - tools/cloud_session/ipv6.py
  - tools/tests/cloud_session/test_ipv6.py
  - tools/review_criteria/criteria.py
  - tools/tests/review_criteria/test_criteria.py
  - .claude/fetch-hosts.json
  - .github/compose-boot-test-exclusions.txt
  - .github/renovate.json5
  - docs/topics/deploy/**
  - docs/topics/records/backup-agent.md
  - docs/decisions/0004-container-access-to-the-docker-api/revision-001.md
  - docs/topics/disaster-recovery/backup.md
  - docs/topics/engineering/conventions.md
  - docs/topics/testing/molecule-testing.md
  - docs/topics/engineering/ci/gates.md
---

# Backup Agent As A Compose App

Moves the one stack that a role deploys from its own templates onto the path every other app takes: its compose file under `docker/`, a `compose_apps` entry on each host that runs it, and the `compose` role's tasks for the deploy. The move has to land as one change, so it is one stage, and the result is checked on a real host before the work closes.

## Scope

In: `docker/backup-agent/` with the compose file and the proxy rules file; a catalog entry and the `compose_self_managed_apps` entry; the `compose_apps` entry on every host with a non-empty `backup_plan`; the role's restructure so it runs the `compose` role's `init` and `deploy` for its own entry and fails when a non-empty plan has none; the catalog validator's two-way check and its tests; the `backup_agent` scenarios taking the compose file by symlink; the boot-test exclusion; removing `backup-agent` from `compose_cleanup_exclude` in the `compose` role's defaults; the service record `docs/topics/records/backup-agent.md` that the catalog entry's `doc:` names; the hardening gate's exception key, the cloud-session IPv6 edit and the review-criteria case, which name the moved files by path; the acknowledgement of the new catalog app in `.claude/fetch-hosts.json`; the moved-file note on ADR 0004's link; the topic docs that state any of this.

Not in: the files the role generates (`conf.d`, `.env`, the GPG key, the notification template, the freshness-check script and units), which stay in the role; when the agent deploys, what it backs up, and how it reaches SeaweedFS; `cloud-sync` and `openbao-backup`, which have no compose file; `ansible/roles/openbao/tasks/main.yaml` and `docs/topics/security/openbao/deployment.md`, which only name `compose_self_managed_apps`; `ansible/roles/compose/meta/argument_specs.yml`, `ansible/roles/compose/tasks/cleanup_orphans.yaml` and `ansible/roles/compose/molecule/cleanup/verify.yml`, which only name `compose_cleanup_exclude`; and `ansible/roles/compose/molecule/reset/verify.yml`, whose `backup-agent-like` fixture is a stand-in for any app with a backup.

## Decision

Implements [ADR 0088 (Role-deployed stack compose)](../decisions/0088-where-a-role-deployed-stack-compose-file-lives/revision-000.md), `approved`; this doc tracks build status only.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Move the stack and deploy it through the `compose` role | In progress | `docker compose config` of the `compose` role's rendering of `docker/backup-agent/compose.yaml.j2` equals today's for each host's `backup_plan`, apart from the two checksum labels the move removes; a catalog entry with only `configs` passes the validator and the tests of every `resolved_apps` consumer; the compose file and rules file are under `docker/backup-agent/`; the catalog, `compose_self_managed_apps` and each backup host's `compose_apps` declare the agent; the role runs `init` and `deploy` for its own entry and fails when a non-empty plan has none; the validator fails a host with the entry and no plan, or a plan and no entry, with unit tests; the `backup_agent` scenarios deploy the symlinked file and pass in CI, including the rules file, the `compose` role's label on it and the absent proxy on a host with no stop-during-backup app; `backup-agent` is in the boot-test exclusion file and not in `compose_cleanup_exclude`; the topic docs describe the result |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] No stack's compose file is outside `docker/<app>/`, Molecule fixtures aside.
- [ ] Each host with a non-empty `backup_plan` declares `backup-agent`, no other host does, and the validator fails a repository where that is untrue.
- [ ] The end-of-run report lists `backup-agent` on every backup host, and orphan cleanup has no special case for it.
- [ ] The rules file the proxy mounts equals its source in `docker/backup-agent/configs/`, and the proxy is recreated when the file changes.
- [ ] The first deploy on a backup host recreates the agent and the proxy once. The next deploy leaves both with the creation times they have, and `cleanup.yaml --check` proposes no change to `backup-agent`.

## Agent handoff

Stop conditions are in [`README.md#stop-conditions`](README.md#stop-conditions); they apply without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** the rules the proxy enforces, the schedules the agent runs, the SeaweedFS credentials it uses, and the files the role generates.
- **Relevant files and interfaces:** `ansible/roles/backup_agent/`, `ansible/roles/openbao/tasks/main.yaml` (the self-managed pattern to follow), `ansible/roles/compose/tasks/init.yaml` and `deploy.yaml`, `ansible/filter_plugins/backup_plan.py`, `tools/ci/gates/app_catalog_rules.py`.
- **Required checks:** `pre-commit run --all-files`; `uv run pytest` from `tools/`; `ansible-lint`; the `backup_agent`, `compose_app` and `compose` Molecule scenarios in CI; the render comparison the exit condition names.

## Risks

- A render that differs from today's, even in whitespace, recreates the agent and proxy on every host at the first deploy. The exit condition compares the renders before the move merges.
- The rules file is deployed to hosts that never start the proxy. It is a 0644 file with no secret in it.
- A host that gains a backed-up app without an entry fails in CI and at deploy time. That is the intent; nothing is skipped quietly.
- The first deploy through the `compose` role recreates the agent and the proxy once on each backup host, because that role labels every service that mounts a file read-only from its stack directory ([`volumes.md`](../topics/deploy/volumes.md#files-mounted-read-only-from-the-stack-directory)). ADR 0088 accepts it; a backup running at that moment is interrupted, so the first deploy is not run in a backup window.
- [`beszel-agent-docker-api-rules.md`](beszel-agent-docker-api-rules.md) names `ansible/roles/backup_agent/files/docker-api-rules.cfg` as its model, and its open item 1 asks how a rules file reaches the host. This project moves that file and answers it for `backup-agent`; this project updates the mention in that doc in the same change, which `allowed_paths` does not bound (project docs are exempt).

## Open items

- Sizing reviewed against ADR 0037 revision 5: kept as one stage. It is a distinct app change with its own design items, and no neighbour's work closes with it.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
