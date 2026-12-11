# Deployment Flow

`deploy.yaml` runs as ordered plays: secrets before anything needs
`ansible_host` resolved, DNS and the reverse proxy live before anything
that depends on them starts, and the SeaweedFS backup bucket created
before anything uploads to it.

```mermaid
flowchart TD
    p0["Play 0 — Secrets<br/>(localhost)"]
    p1["Play 1 — System setup<br/>(managed_hosts)"]
    p2["Play 2 — Deploy Caddy<br/>(managed_hosts)"]
    p3["Play 3 — Configure BIND9<br/>(services)"]
    p4["Play 4 — Deploy Compose apps<br/>(managed_hosts)"]
    p5["Play 5 — Ensure<br/>SeaweedFS backup bucket<br/>exists (storage)"]
    p6["Play 6 — Wire lldap,<br/>tinyauth, openbao<br/>into step-ca (security)"]
    p7["Play 7 — Ensure<br/>lldap's observer<br/>account (security)"]
    p8["Play 8 — Deploy backup<br/>agent (managed_hosts)"]
    p9["Play 9 — Deploy cloud sync<br/>(storage)"]
    p10["Play 10 — Report deploy<br/>results (localhost)"]

    p0 --> p1 --> p2 --> p3 --> p4
    p4 -- "SeaweedFS<br/>deployed" --> p5
    p4 -- "lldap, step-ca,<br/>tinyauth deployed" --> p6
    p4 -- "lldap<br/>deployed" --> p7
    p4 -- "volumes<br/>created" --> p8
    p5 -- "bucket must<br/>exist first" --> p8
    p6 ~~~ p7
    p8 -.-> p9
    p9 -.-> p10

    style p9 stroke-dasharray: 5 5
    style p10 stroke-dasharray: 5 5
```

The two dashed edges are ordering, not dependencies: Play 9 reads each backup host's cloud targets from static `hostvars`, so it does not need Play 8, and Play 10 only needs to run after the plays whose results it reads ([the deploy report](#the-deploy-report)).

## Plays

| Play | Hosts | What it does | Why here |
| :-: | :--- | :--- | :--- |
| 0 | `localhost` | Resolves every value in `secret_catalog.yaml` ([notes](#play-0-notes), [`secrets.md`](../security/secrets.md)). | Every host's `ansible_host` resolves through a secret, and Play 1's fact-gathering needs a live connection. |
| 1 | `managed_hosts` | Installs Docker Engine and the guest agent and creates the stacks directory; no containers start. `compose_apps` is resolved against `app_catalog` where each later play reads `resolved_apps`. | Never `all`: that includes `controller`, which must never get Docker or a container. Lives in `predeploy.yaml`, which `deploy.yaml` imports and which runs on its own ([below](#running-play-1-alone)). |
| 2 | `managed_hosts` | Renders each host's `Caddyfile`, pulls the custom Caddy image (DigitalOcean DNS plugin, built in CI), starts or restarts it, then installs the certificate-expiry check timer. See [`caddy.md`](../services/caddy.md) and [`telegram-notifications.md`](../monitoring/telegram-notifications.md). | Routing is live before any backend app starts. |
| 3 | `dns` (`services` only) | Scrapes `dns_zones` from every `app_hosts` member, renders zone files, deploys BIND9 and repoints the host's own resolution at it. See [`bind9.md`](../services/bind9.md). | |
| 4 | `managed_hosts` | Provisions directories and configs for, and starts, every app except `caddy`/`bind9` (Plays 2–3), `backup-agent` (Play 8) and `openbao`, which deploys itself by a task at the start of this play ([`roles/openbao`](../../../ansible/roles/openbao)). | |
| 5 | `storage` | Creates the `homelab-backups` bucket; SeaweedFS doesn't create one on first `PUT`. See [`backup.md`](../disaster-recovery/backup.md). | After SeaweedFS deploys in Play 4, and before Play 8, or the first upload fails with `NoSuchBucket`. |
| 6 | `security` | Wires lldap, tinyauth and openbao into step-ca ([below](#play-6-certificates)). | After lldap, step-ca, tinyauth and openbao deploy in Play 4. |
| 7 | `security` | Ensures lldap's `observer` account exists ([`lldap.md`](../services/lldap.md#bootstrapping-the-observer-account)). | After lldap deploys in Play 4; independent of Play 6, since it needs only lldap's web port. |
| 8 | `managed_hosts` | Deploys the backup agent, the `backup-agent` entry of the host's `compose_apps`, through the `compose` role's `init` and `deploy`; each host's schedules come from its `backup_plan` ([`backup.md`](../disaster-recovery/backup.md)). | Last among `managed_hosts` plays: it mounts other apps' named volumes as `external: true`, which needs Play 4's volumes and Play 5's bucket. |
| 9 | `storage` | Installs `cloud-sync.timer` and `cloud-sync.service`, which relay SeaweedFS archives to R2/B2/OCI ([`backup.md`](../disaster-recovery/backup.md)). | Not a hard dependency on Play 8: it reads every backup host's `backup_plan` through static `hostvars`. It sits after Play 8 as the next backup stage. |
| 10 | `localhost` | Prints one report of every host's apps by outcome, `caddy`, `bind9`, `backup-agent` and `openbao` included; see [The deploy report](#the-deploy-report). | Last, so it reads what every host recorded; `localhost`, so it prints once rather than once per host. |

## Play 6: certificates

| Role | Does |
| :--- | :--- |
| `step_ca_client` | Caches step-ca's root certificate on the host |
| `step_ca_cert` (lldap) | Issues lldap's LDAPS certificate and installs its renewal timer |
| `tinyauth_ca_trust` | Writes the CA bundle tinyauth needs to its stack directory and recreates tinyauth when it changed |
| `step_ca_cert` (OpenBao) | Issues OpenBao's listener certificate ([`deployment.md`](../security/openbao/deployment.md)) |

`step` runs from the `smallstep/step-cli` image ([`lldap.md`](../services/lldap.md)).

## Running Play 1 alone

`playbooks/predeploy.yaml` is Play 1 and reads no secret, so it runs without
Play 0 and without OpenBao, and needs no `localhost` in `--limit`. That
holds for a host whose address comes from the generated inventory
(`tofu-hosts.yaml`), which is an IP; a host addressed by name still needs
`bootstrap-secrets.yaml` ahead of it, since the name resolves through
`secrets_generated`.

```sh
ansible-playbook playbooks/predeploy.yaml --limit security
```

It is the only part of `deploy.yaml` that can run on a rebuilt `security`
before OpenBao and step-ca exist there: Play 0 logs into OpenBao and reads
step-ca's root certificate from `security`'s Docker. It is the first step of
[Rebuilding `security`](../security/openbao/backup-restore.md#rebuilding-security).

## Play 0 notes

Play 0 is imported from `bootstrap-secrets.yaml`. Before your first
deploy, run `cd tools && python3 -m openbao_utils.bootstrap` once to
supply the manual secrets.

It targets `hosts: localhost`, not a real host: `include_role` eagerly
resolves `remote_addr` for the *current* play host regardless of a child
task's own `delegate_to`, so the results are then propagated onto every
real host's hostvars (`delegate_to` + `delegate_facts: true`; see
`bootstrap-secrets.yaml`'s own header). Because `localhost` isn't in
`managed_hosts`, `--limit managed_hosts` alone silently skips this play;
always use `--limit managed_hosts,localhost`.

`restore.yaml` can't import this play the same way (its role can't split
across two plays); it takes `bootstrap-secrets.yaml` as a separate file
on the same command line instead.

## The deploy report

Every app's outcome is appended to the host's `compose_app_results` as it
finishes: `ok` or `changed` by `compose/tasks/deploy.yaml`, which `caddy`,
`bind9`, `backup-agent`, `openbao` and the `compose_app` loop all go through, and `failed`
by `compose_app` when `compose_app_continue_on_error` lets the batch carry
on. Play 10 groups them per host with the `deploy_report` filter
([`ansible/filter_plugins/deploy_report.py`](../../../ansible/filter_plugins/deploy_report.py))
and prints the result once, in the order `failed`, `unfinished`, `changed`,
`ok`, leaving out an outcome with no apps. An app a host resolved but never
recorded is `unfinished`: the host stopped before it finished.

The report does not print when:

- no host recorded a result, as in a `--tags` run that deploys nothing;
- every host in one play fails, since Ansible ends the run there. The
  failed apps are still named by the `Fail if any app failed to deploy` task
  in `compose_app`;
- the run is limited without `localhost`, as for Play 0
  ([notes](#play-0-notes)).

## Roles

Role-by-role reference lives in [`ansible.md`](ansible.md#roles).

## The App Catalog

`group_vars/all/app_catalog.yaml` defines everything about an app that
doesn't vary per host: directories, named volumes (see
[`volumes.md`](volumes.md)), scripts/config templates, and Caddy
upstream/auth. `no_log: true` on a `configs` entry keeps a real secret
out of `--diff` output (see [`secrets.md`](../security/secrets.md)).

Each `host_vars/<host>.yaml` then only lists which apps that host runs
and, for routable apps, the hostname to expose:

```yaml
compose_apps:
  - name: dashy
    routes:
      default:
        host: dashy
```

`resolved_apps` (`group_vars/all/main.yaml`) merges each host's entry
with its `app_catalog` definition through the `resolve_apps` filter
(`ansible/filter_plugins/resolve_apps.py`; dicts merge, lists are
replaced). Every downstream role reads only `resolved_apps`, and any
host's value is readable through `hostvars` without that host's play
having run.

`backup_plan` (also `group_vars/all/main.yaml`) does the same for
backups: the `backup_plan` filter lays each resolved app's `backup:`
block over `backup_defaults` and returns one fully resolved entry per
app with backup volumes. `backup_hosts` lists the hosts whose plan is
non-empty; each gets a path-scoped SeaweedFS identity
(`docker/seaweedfs/configs/s3-identity.json.j2`) and needs its own
`seaweedfs-s3-*-<host>` secret pair, or the deploy fails on the missing
variable. `backup_agent` reads its own host's `backup_plan`, and a host that has one lists `backup-agent` in its `compose_apps` (a host with none must not; `app_catalog_rules` fails either way);
`cloud_sync` and `restore_discovery` read every backup host's. See
[ADR 0068 (Backup defaults)](../../decisions/0068-where-per-app-backup-settings-get-their-defaults/revision-000.md).

See [`adding-an-app.md`](adding-an-app.md) for a worked example.

## Tags

| Tag | Covers | Skips |
| :--- | :--- | :--- |
| `initial-setup` | Docker Engine + qemu-guest-agent install (Play 1) | Everything else still runs. |
| `images` | Pull the images a host doesn't have, rebuild the apps built on the host, and recreate containers whose image reference or mounted files changed (Plays 2–9) | Config rendering, directory/volume provisioning, Docker install |
| `infra` | Re-render Caddyfile/`named.conf`/zones, write each stack's `compose.override.yaml` and run `up`, so a service whose mounted files changed is recreated, restart only changed containers | Explicit image pulls/rebuilds, directory/volume provisioning, Docker install |

Under `infra`, `compose/tasks/deploy.yaml` runs for the apps whose own deploy task carries the tag, `caddy` and `bind9`. Its `up` applies whatever the stack directory holds and removes the containers of a service the compose file no longer defines (`remove_orphans`), since every service has a fixed `container_name` that Caddy routes by and a renamed one would otherwise keep running beside its replacement. It also recreates a service whose label from [the mounted-file check](volumes.md#files-mounted-read-only-from-the-stack-directory) changed, and pulls an image that a compose file left by an earlier run names and the host lacks. A recreated app is reported `changed`, as under `images`, and its catalog `restart_after` apps restart; no catalog entry of those two has one.

The mounted-file tasks and `up` are tagged `always`, so they run in every pass that includes that file, `--skip-tags infra` included. A task tagged both `images` and `infra` is skipped when either tag is.

`preinit` (the stacks directory) and the `secrets` role always run regardless
of tags, since everything else reads their output. One-time provisioning (`caddy`/`bind9`
init, `compose_app`'s per-app init) has no tag and only runs on a full,
untagged pass — `images`/`infra` both assume the host is already
provisioned.

Ansible filters dynamic includes per hop, so a tag must be applied at
every level of an include chain, not just the leaf task — and block-level
tags are avoided here since a block's tag runs everything nested inside
it unconditionally, including untagged tasks reached through further
includes. Tasks under `block`/`rescue` are tagged individually instead.
