---
id: EXP-host-drift-detection
title: "How could the lab notice that a host no longer matches what `main` declares?"
type: exploration
status: open
summary: "Whether a scheduled job can report a host that differs from `main`, given that `deploy.yaml` does not run in check mode, and what such a job may touch."
topic: deployment-platform
related: [ADR-0044]
---

# How could the lab notice that a host no longer matches what `main` declares?

A host differs from `main` when something was changed on it by hand, or when a deploy that should have converged it did not.
The question is whether a scheduled job can report that, with a verdict that means something, and what it would be allowed
to change.

## What bears on it

- **What runs today.** The CD agent's `deploy` job runs `deploy.yaml` when `main` holds a commit it has not deployed, and its
  other jobs run on calendars ([`cd-agent-host.md`](../topics/deploy/cd-agent-host.md)). A hand change to something a role
  manages stays until a deploy next converges it.
- **`deploy.yaml --check` does not work.** `ensure_vault_secret` generates a secret when a read finds nothing and declares no
  check-mode support, and [`network-infra.md`](../topics/infra/network-infra.md) records that `--check` puts the secrets play
  in check mode, which fails. What stops it and how far to take it is weighed in the question on check mode of the deploy.
- **Some plays already report change without applying it.** Tailscale takes `-e network_infra_check=true`, the OPNsense gateway
  takes `--check --diff`, and `cleanup.yaml` takes `--check --diff`
  ([`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md), [`cleanup.md`](../topics/deploy/cleanup.md)).
- **Roles that use modules** (`compose`, `caddy`, `backup_agent`, `bind9`) can report change in check mode. How the
  `community.docker.docker_container_exec` tasks behave there has not been checked.
- **How a job reports.** Without `--on-change` a CD agent job runs the latest `main` and records nothing
  ([`cd-agent-runner.md`](../topics/deploy/cd-agent-runner.md)), and its heartbeat is pushed on success only
  ([`gatus.md`](../topics/monitoring/gatus.md#pushing-from-a-job)), so a drift verdict would be the job failing, not data it
  carries.
- **OpenTofu is a separate question.** [`tofu-plan-guard.md`](../projects/tofu-plan-guard.md) leaves a plan job on the CD agent
  out of its scope.
- **Not examined.** What `deploy.yaml` reports in check mode on a host that has just been converged (a run that reports change
  with nothing drifted makes the verdict noise), which tasks cannot preview at all and so would hide drift, and which identity
  a check run would use and what it would read.

## Options

1. **Check mode of `deploy.yaml` with the secrets play kept out of it**, the shape of `network_infra_check`. It reports the
   changed tasks of the real playbook. The secrets play has to run for real or gain a read-only mode, since a check run should
   create nothing, and tasks that always report change make the verdict noisy.
2. **A scheduled run of `deploy.yaml` with no new-commit gate**, read for its change count. It detects and repairs in one run, but
   it applies changes outside a promotion, overwrites a hand change before anyone sees it, and needs the runner or the playbook to
   turn a change count into a failure.
3. **Narrow checks per kind of drift**, such as a running container's image digest against its pin or a rendered file against its
   template. New tooling for each kind and coverage only as wide as what was written, with no check mode needed.
4. **Nothing beyond the deploy on each new commit.**

## Leaning

Find the first fact before choosing: run `deploy.yaml` in check mode, with the secrets play handled as Tailscale's is, against one
converged host and read what it reports. Few changes make option 1 cheap. A long list with nothing drifted makes option 3, or a
narrower option 1, the realistic path.
