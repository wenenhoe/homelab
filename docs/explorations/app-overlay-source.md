---
id: EXP-app-overlay-source
title: "How can an application be declared and deployed from a source outside this repository?"
type: exploration
status: open
summary: "Whether the app catalog, the generated routes and names, the backup plan and the checks can take a second source of applications through a generic extension point, and what each way of deploying that source costs in recovery and in checks."
topic: deployment-platform
related: [ADR-0044, ADR-0068, ADR-0100]
---

# How can an application be declared and deployed from a source outside this repository?

Today an application is declared in this repository, in its catalog and host variables and its `docker/` directory, and
shows in everything generated from them. The question is whether a second source can add applications to a deploy through an
extension point that names no application, and what carries that source's declaration and deployment, what it does to
recovery, and what the repository's checks make of it.

## What bears on it

- **Where an application appears.** The catalog (`app_catalog.yaml`), `compose_apps` in the host variables, and the
  compose directory read through `compose_source_dir`; a required service record
  ([ADR 0100](../decisions/0100-recording-a-system-s-integration.md)); and what is generated: the BIND9 zone, the Caddyfile,
  the backup plan ([ADR 0068](../decisions/0068-backup-defaults.md)), the coverage table, the Gatus endpoints from
  `heartbeat_jobs`, the secret catalog, and Renovate rules that name images by path.
- **How the merge works.** `resolved_apps` merges each `compose_apps` entry over its catalog entry
  (`ansible/filter_plugins/resolve_apps.py`). Ansible replaces a same-named variable, so a second source needs distinct
  names merged inside `resolved_apps`; the same holds for a second inventory source or an extra-vars file.
  `compose_apps` is also read directly: the cleanup role takes the stacks it keeps from it and tears down every other deployed
  stack except `compose_cleanup_exclude`, so a hook that merges into `resolved_apps` alone leaves the cleanup free to remove
  what the second source deployed. These are read from the files and not run.
- **Whole-file outputs.** The Caddyfile and the zone are rendered from the complete list of apps. A run that renders them
  without the second source's entries removes its route and name, and a run with only those entries removes the others.
  Whatever deploys this repository must carry the second source's declaration, or its artifacts must live in files this
  repository's run does not own.
- **What the checks do.**

  | Check | A source in no file here | A source merged at run time |
  | :--- | :--- | :--- |
  | `check-app-catalog` | Reads the files here only, and fails a `compose_apps` entry with no catalog entry | Its invariants are not applied to the second source, which needs its own copy of the gate |
  | The drift check and the service-record rule | Pass | The second source's records need a format and a check |
  | `check-secret-catalog` | Passes | A second secret catalog needs the same rules |
  | Compose hardening checks | Not run on a directory outside `docker/` | The `cap_drop: [ALL]` and `no-new-privileges` default needs the same gate run on the second source |
  | Coverage table and the image assessment | Do not list it | Image pins need their own update path |

- **How a deploy runs.** The CD agent fetches `main` anonymously over `https` and ignores `GIT_*` variables and git
  configuration ([`cd-agent-runner.md`](../topics/deploy/cd-agent-runner.md)). [ADR 0044](../decisions/0044-cd-agent-trigger.md)'s
  invariants are that nothing GitHub sends starts a job, a job runs only a commit it fetched from `origin/main`, and the agent holds
  no GitHub write credential. A second source that is fetched with a credential does not fit the second of them.
- **Not examined.** Where a read credential for a second source would be kept and which role would hold it, what backs up the
  second source itself, and whether the zone already answers by a wildcard.

## Options

- **A. A second source applied by hand from the operator host, through a generic hook.** The hook merges optional variables into
  `resolved_apps`, `compose_apps`, `heartbeat_jobs` and the secret catalog, adds a second source directory beside
  `compose_source_dir`, and an include directory for Caddy and zone snippets. It costs no change to the agent, and it fights the
  `deploy` job once that runs, since each commit converges Caddy and DNS to the list it holds, unless the second source's artifacts
  are snippet files the run does not render over. A hand apply is also the step most likely to be forgotten after a rebuild.
- **B. The same hook, deployed by a CD job of its own with a read-only token.** The job fetches the second source as well as `main`
  and records both commits as one deployed state. It changes `run_job.py` in the code that fetches input, and the second invariant
  of ADR 0044 no longer holds as written, so a revision of that decision is likely.
- **C. A deploy repository of its own with a playbook that reuses these roles.** Nothing new here if every role takes its inputs as
  variables. Roles that render a whole-file output from the complete list cannot run from a playbook holding only a subset without
  overwriting the rest, so it either runs them with the union, which is option A with this repository as a dependency, or this
  repository gains snippet includes, which is a generic hook again. Two playbooks have to be kept in step with role interfaces this
  repository changes freely, with no check that the second still works after a change.
- **D. An own host with its own Caddy and a wildcard record.** It avoids the merge and the run-order conflict. It costs a host the
  node may not have the room for, and the backup path and the image source need the same treatment.
- **E. Encrypting the files in this repository.** Ciphertext, its size and its change dates stay in history, the key becomes a secret
  the agent needs, and the checks still see the application. Rejected unless the others are ruled out.
- **F. A git submodule of the second source.** Rejected: the submodule's URL and path are in this repository.

A change here would be an extension point that describes the mechanism as a second inventory source and nothing more: optional
variables with distinct names, merged where `resolved_apps` and `compose_apps` are read, a second source directory, an include
directory for Caddy and zone snippets and a heartbeat list, and tests that pass with all of them unset. Every check named above must
still pass with no second source, and none may read a path outside this repository. A hook that is the first of its kind is a decision
once chosen.

## Leaning

Option A first, with the second source's artifacts kept in snippet files so the public run does not render over them, and B only if
the hand apply is the step that gets forgotten. What would change it: the snippet directories prove not to cover the routes and names
the whole-file outputs need, which pushes towards the union in option C or a deploy job that carries the second source.
