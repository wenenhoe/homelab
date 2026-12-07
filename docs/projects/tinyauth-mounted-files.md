---
id: PROJ-tinyauth-mounted-files
title: "Tinyauth Mounted Files"
type: project
status: building
blocked: false
summary: "Mount tinyauth's config file and CA bundle read-only from the stack directory, so neither is seeded into the volume that holds its database."
decision: ADR-0087/0
allowed_paths:
  - docker/tinyauth/**
  - ansible/roles/tinyauth/**
  - ansible/roles/tinyauth_ca_trust/**
  - ansible/inventory/group_vars/all/app_catalog.yaml
  - docs/topics/records/tinyauth.md
  - docs/topics/deploy/volumes.md
  - docs/topics/services/lldap.md
  - ansible/playbooks/deploy.yaml
  - ansible/roles/compose/tasks/init.yaml
  - ansible/roles/compose/tasks/seed_pending.yaml
  - ansible/roles/compose/tasks/restart_pending.yaml
  - ansible/roles/compose/meta/argument_specs.yml
  - docs/topics/deploy/deployment-flow.md
  - docs/topics/testing/molecule-testing.md
super_project: compose-stack-files
---

# Tinyauth Mounted Files

Moves the two files Ansible renders for `tinyauth` out of its `data` volume and into read-only bind mounts, following [ADR 0087 (Ansible-rendered files in containers)](../decisions/0087-delivering-files-ansible-renders-to-a-container/revision-000.md). It is the one app that the closed `bind-mounted-config-files` project left in a volume, since its two paths are set by environment variables and could move, which the ADR's Decision asks for.

## Scope

In: `tinyauth`'s rendered `config.yaml`, its combined CA bundle `ca-bundle.pem`, the `tinyauth_ca_trust` role that writes the bundle, and removing both files from the running host's `data` volume, `_staging/data` and seed record. Not in: `tinyauth.db` and anything else the app writes to `data`, which stays a volume, and the other apps' volumes.

## Decision

Implements [ADR 0087 (Ansible-rendered files in containers)](../decisions/0087-delivering-files-ansible-renders-to-a-container/revision-000.md), `approved`; this doc tracks build status only.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Config file | Done | `config.yaml` is mounted read-only from the stack directory at mode `0600` with `no_log`, `TINYAUTH_CONFIGFILE` points at it, and the `data` volume no longer receives it; a changed file recreates `tinyauth` in the same deploy run and logins still work |
| 2 | CA bundle | Done | `tinyauth_ca_trust` writes `ca-bundle.pem` to the `ca` directory of the stack, which exists before `tinyauth` first starts, `tinyauth` mounts that directory read-only and `SSL_CERT_FILE` points into it; LDAPS verification against step-ca-issued certificates still passes and a changed bundle recreates `tinyauth` |
| 3 | Files left in the volume on the running host | In progress | `config.yaml` and `ca-bundle.pem` are removed from `tinyauth_data`, with `_staging/data` and the seed record, on `security`, and no doc names them there |

Stage status is `Not started`, `In progress`, or `Done`.

### Stage 3 on `security`

The code for the other stages leaves `config.yaml` and `ca-bundle.pem` in the `tinyauth_data` volume, and their copies in `_staging/data` and the seed record in `_seed/data`, where nothing reads them. The run is the maintainer's, after the two stages above are deployed to `security` and `tinyauth` is healthy on its mounted files, since removing them earlier leaves it without a config. Nothing in the repository removes them: `volume-file-rm.yaml` reaches the volume and not the stack directory ([`cleanup.md`](../topics/deploy/cleanup.md#pruning-stale-volumes-on-stacks-that-are-still-deployed)).

Preview the removal from the volume, which stops `tinyauth` and starts it again:

```sh
cd ansible
ansible-playbook playbooks/volume-file-rm.yaml --limit security,localhost -e volume_rm_app=tinyauth -e volume_rm_volume=data -e '{"volume_rm_paths": ["config.yaml", "ca-bundle.pem"]}' -e volume_rm_confirm=true --check
```

Remove them:

```sh
ansible-playbook playbooks/volume-file-rm.yaml --limit security,localhost -e volume_rm_app=tinyauth -e volume_rm_volume=data -e '{"volume_rm_paths": ["config.yaml", "ca-bundle.pem"]}' -e volume_rm_confirm=true
```

Remove the staged copies and the seed record from the stack directory:

```sh
ssh security 'sudo rm -r /opt/stacks/tinyauth/_staging/data /opt/stacks/tinyauth/_seed/data'
```

Then show that nothing is left and `tinyauth` is healthy. The first command lists the volume, so it must print `tinyauth.db` and no other file this project moved:

```sh
ssh security 'sudo docker run --rm -v tinyauth_data:/data:ro alpine ls -A /data'
```

```sh
ssh security 'sudo docker inspect -f "{{.State.Health.Status}}" tinyauth'
```

Mark the stage `Done` when both answer as stated.

## Acceptance criteria

- [ ] No file Ansible renders for `tinyauth` sits in its `data` volume.
- [ ] Both files are mounted `:ro` from the stack directory at a path outside every volume, and a deploy that changes one recreates `tinyauth` and no other service.
- [ ] `pre-commit run --all-files` passes.

## Agent handoff

- **Allowed to change:** `allowed_paths`, which the change that sets `status: building` declares.
- **One stage at a time:** work the first stage that is not `Done`, deliver it, and stop.
- **Must not change:** any ADR revision beyond the edits [`docs/decisions/README.md#assumptions`](../decisions/README.md#assumptions) permits; the Decision of ADR 0087; `tinyauth.db` or anything else the app writes.
- **Relevant files and interfaces:** `docker/tinyauth/compose.yaml` and `docker/tinyauth/configs/config.yaml.j2`; `ansible/roles/tinyauth_ca_trust/`; the `tinyauth` entry of `ansible/inventory/group_vars/all/app_catalog.yaml`; [`volumes.md`](../topics/deploy/volumes.md#files-mounted-read-only-from-the-stack-directory) for the rule and the label.
- **Required checks:** `pre-commit run --all-files`; `pytest ansible/tests/ tools/tests/`; the Molecule scenarios of every role a stage touches.

## Risks

- `ca-bundle.pem` is written once `tinyauth` is running, and the role fails if it is not. A mounted file has to exist before its container first starts, or Docker creates a directory at that path, and the bundle needs step-ca's root, which exists only after step-ca is up. `tinyauth` therefore mounts the `ca` directory, which the catalog creates, and not the file.
- The `homelab.mounted-files-sha256` label is readable by anything with Docker API access. `config.yaml` holds the LDAP observer password, which is a generated random value (`source: hex`), so a checksum gives nothing away; a value a person chose would stop the work.
- `tinyauth` runs as root with `DAC_OVERRIDE`, so the owner of a mounted `0600` file does not decide whether it can read it.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
