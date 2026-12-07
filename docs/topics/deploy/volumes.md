# Named Volumes: Storage Architecture

Persistent app data lives in Docker-managed named volumes, not bind
mounts — see [ADR 0005 (Persistent container state)](../../decisions/0005-persistent-container-state-and-host-permissions/revision-000.md)
for why. An app's stack directory under `compose_deploy_dir` still holds
its `compose.yaml` and rendered `.env`/scripts, but real state (databases,
caches, certs, world saves) lives in a volume Docker owns, created and
populated by Ansible rather than a `./data`-style host path.

## Declaring volumes

A `volumes` list in an app's `app_catalog` entry triggers this. An app
with no `volumes` key is unaffected (see
[Backward compatibility](#backward-compatibility-with-bind-mounted-apps)):

```yaml
app_catalog:
  dashy:
    volumes:
      - name: data
    configs:
      - src: conf.yaml.j2
        dest: "data/conf.yml"
```

Each entry becomes a Docker volume named `<app>_<name>` (see `ensure_volume.yaml`), referenced in `compose.yaml` as an `external: true` volume so Ansible — not `docker compose` — owns its lifecycle:

```yaml
services:
  dashy:
    volumes:
      - data:/data
volumes:
  data:
    external: true
    name: dashy_data
```

## Volume creation (`ensure_volume.yaml`)

For each declared volume, `roles/compose/tasks/ensure_volume.yaml` creates
the volume when the host does not have it (`community.docker.docker_volume`),
labelled `homelab.app`/`homelab.volume`. `init.yaml` lists the host's volumes
once for the app, so a volume that exists costs no Docker call of its own. The
labels let
`cleanup.yaml` find and remove it later even after the `app_catalog` entry is
gone; see [`cleanup.md`](cleanup.md). A new app starts with an empty volume.

## Ansible-managed content: staging and seeding

Some volumes need to hold files Ansible generates — rendered configs,
static scripts — not just app-written data. Ansible can't write directly
into a volume's mount target, so anything whose `configs`/`scripts` `dest`
matches a declared volume name is rendered to a staging path
(`<app>/_staging/<volume>/...`) and copied in whenever the volume does not
hold what was last seeded from it:

```yaml
configs:
  - src: conf.yaml
    dest: data/conf.yaml    # "data" matches a declared volume -> staged + seeded
  - src: env.j2
    dest: .env               # no volume named ".env" -> deployed directly, as always
```

The `app_deploy_plan` filter classifies each item once per app (`compose_app_deploy_plan`):

| | Direct | Seeded |
| :--- | :--- | :--- |
| Which items | `dest` names no declared volume; a script when the app has no `scripts` volume | `dest` is inside a declared volume; a script when it has one |
| Written to | the final path | `<app>/_staging/<volume>/` |
| Change detection | by the task that writes it | the volume's [seed record](#the-seed-record) against its staged tree |
| Reaches the stack | as written | `seed_pending.yaml` seeds a volume whose record differs from its staged tree (`seed_volume.yaml` copies it in with `cp -a /src/. /dest/`) and leaves a restart pending, which `deploy.yaml` carries out |

A `dest` naming a volume with nothing inside it (`data`, not `data/<file>`) fails the run, naming the app and volume. The copy only adds or overwrites staged files, so an app's own runtime data in the volume is left alone. A seeded file the app edited is copied over again only when the volume is seeded again, as it was before.

### The seed record

What was seeded and what is owed to the running app are kept on the host, in `<app>/_seed/<volume>/`, outside `_staging` so a seed never copies them into the volume or a backup of it. Neither depends on whether a task changed a file in the run, so a run that stopped part way is finished by the next one:

| File | Written | Says |
| :--- | :--- | :--- |
| `seeded` | after a seed has copied successfully | the digest of the staged tree (path, type, mode, owner and content of every entry, the part of a file `cp -a` carries) and the volume's creation time |
| `restart-pending` | before the copy starts, so a seed that fails part way owes it too | a restart is owed to the app |

- **When a volume is seeded.** `seed_pending.yaml` computes the digest and the creation time and seeds when they are not what `seeded` holds. A failure after the content was staged, before the seed finished or before `seeded` was written therefore leaves the volume to be seeded by the next run, whether or not the staged file changed again.
- **A record that cannot be read.** Only a `seeded` file that is missing means nothing was seeded. One that is there and cannot be read stops the run, and so does a comparison container that never ran (the Docker API refused, the image would not pull), since either would otherwise read as "differs" and copy the staged tree over what the app changed.
- **A volume that was created again.** `ensure_volume.yaml` writes `absent` to `seeded` before it creates a volume that does not exist, and the creation time is part of the record. A volume's creation time has a resolution of a second, so the first covers one created again at once, and the second covers one created outside Ansible.
- **When the app is restarted.** `restart_pending.yaml`, which `deploy.yaml` runs after the stack is up, restarts the app when a `restart-pending` file exists and removes it only once the restart has succeeded. A run that stopped between the seed and the restart, or whose restart failed, restarts on the next one; a run with nothing pending restarts nothing and its report says `ok`. `compose_app_extra_changed` is set to whether a restart was pending. The apps in the app's catalog `restart_after` are owed a restart once it has restarted, which is recorded the same way ([`adding-an-app.md`](adding-an-app.md)).
- **A volume with no record.** One seeded before records existed, or one whose seed failed, has no `seeded` file. Every staged file that is in the volume with the same content is taken as it is: the record is written and nothing is seeded or restarted, which matters for an app a restart would seal (`openbao`). Anything else is seeded. Owner and mode are not compared there, so a volume that differs only in those is taken as it is, and a staged change seeds it. A file the app edited is a difference, so a volume with no record is seeded over it once.
- **Cost.** A run reads the volume's creation time, finds the staged tree with its checksums and reads two small files per seeded volume. No container runs unless a volume is seeded or has no record, and the app's container is not entered.

A stale volume's record and staged tree are removed with it by [`cleanup.yaml`](cleanup.md#pruning-stale-volumes-on-stacks-that-are-still-deployed).

`reset_volume.yaml` seeds with `seed_volume.yaml`, so it writes the same record, and it removes `restart-pending` after it has recreated the app from the reset volume.

## Self-managed apps (`bind9`, `caddy`)

`bind9` and `caddy` deploy themselves outside the generic `compose_app`
batch role, and `bind9` points its rendering at a staging path
(`bind9_config_dir` → `_staging/config`) and seeds it with `seed_pending.yaml`
(`include_role: {name: compose, tasks_from: seed_pending}`) after its own
checks, so the seed follows the same record as any other volume. `init.yaml`
seeds only the volumes the catalog stages into, so it never seeds these.

`caddy` has no volume for its Caddyfile. It renders `Caddyfile.staged` in its
stack directory, runs `caddy validate` on it on every run, and copies it to
`Caddyfile` only once that passes, so a file Caddy rejects stops the play and is
not served, on that run or a later one. Caddy mounts `Caddyfile` read-only, and
the deploy recreates it when the file changed
([below](#files-mounted-read-only-from-the-stack-directory)).

Under `--tags`, the seed tasks are tagged `infra` and run with the role that
stages the volume, and the restart is tagged `infra` too. `--tags images` brings
the stack up (`up` is tagged `always`) and leaves a pending restart for a run
that reaches it, and `--tags infra` seeds and restarts without pulling images.
`caddy`'s copy of the Caddyfile is tagged `infra`, and its recreation is `up`'s.

## Single-file and subdirectory mounts

A few mounts are a subdirectory of a volume, not the whole volume — Docker Compose's `volume.subpath` long syntax handles this:

```yaml
volumes:
  - type: volume
    source: data
    target: /app/world
    volume:
      subpath: world            # minecraft's world directory, out of the shared data volume
```

`minecraft`'s `bluemap` service mounts just the `world` subdirectory out of the
shared `data` volume it otherwise doesn't own. Needs Docker Engine
25+/Compose CLI v2.22+ for subpath support.

## Files mounted read-only from the stack directory

A file or directory that Ansible renders or copies into the stack directory, that the container only reads and that nothing in the container writes beside, can be bind-mounted `:ro` from there instead of seeded into a volume ([ADR 0087 (Ansible-rendered files in containers)](../../decisions/0087-delivering-files-ansible-renders-to-a-container/revision-000.md)). The mount is outside every volume, and a mounted secret keeps `no_log` and a mode that excludes other users, set in its catalog entry like any direct config.

A running container keeps the old content of a file that Ansible replaced, because `template` and `copy` rename a new file over it, and Compose does not notice a changed bind-mounted file. The deploy tasks therefore recreate the service that mounts it:

- Before any Compose call, under whichever tag selection reaches it, `deploy.yaml` reads the deployed `compose.yaml` and finds each service's read-only bind mounts whose source is inside the stack directory, in short and long syntax ([`compose_mounts.py`](../../../ansible/filter_plugins/compose_mounts.py)). Named volumes, writable binds, the Docker socket and any other host path are not counted.
- It writes `compose.override.yaml` in the stack directory, which Compose reads from the project directory without being named. It gives each such service a `homelab.mounted-files-sha256` label: a checksum of the mounted files as they are on the host, with a missing path counted as its own state.
- A changed label recreates that service in the same run and no other. The label is derived from the files and not from a task's `changed` result, so the run after one that failed between writing a file and deploying recreates it too.
- An app with no such mount gets no override file, and one left from before is removed.
- The label is readable by anything with access to the Docker API, so a file that holds a secret is mounted this way only when every secret in it is a generated random value.

`tinyauth` mounts the directory `ca`, not the file inside it, for its CA bundle: `tinyauth_ca_trust` writes `ca/ca-bundle.pem` once step-ca's root exists, which is after tinyauth first starts, and a file mounted before it exists becomes a directory. The catalog's `create_dirs` makes `ca` before the first start, and the deploy recreates `tinyauth` when the bundle in it changes.

A mounted secret is owned by the user its container's process reads it as, which the catalog entry names with `owner` and `group`, since nothing in the container chowns a file mounted from the stack directory. `seaweedfs` mounts `s3-identity.json` at mode `0600`, `no_log`, owned by uid and gid 1000, the image's `seaweed` user: the container starts as root without `DAC_OVERRIDE` and drops to that user before it reads the file, so a file owned by anyone else is unreadable there.

A mounted file must exist before its container first starts, or Docker creates a directory at that path: the file is written by `init.yaml`, before the stack comes up. Files seeded into a volume keep the [pending restart](#the-seed-record), and a directory where the app writes beside a file Ansible placed stays a volume.

## What stays a bind mount

- **Host system resources** — the Docker socket (`backup_agent`/`beszel-agent`'s
  `dockerproxy` sidecars).
- **Anything not declared as a volume.**
- **Files mounted read-only from the stack directory**, as above.

## Backward compatibility with bind-mounted apps

An app with no `volumes` key is unaffected: `ensure_volume.yaml` runs zero
times, no config/script `dest` can match a volume name so everything
routes to `direct`, and staging/seed tasks loop over empty lists. A new
experimental stack using plain `./data:/data` bind mounts and
`create_dirs` deploys exactly as before — named volumes are opt-in per app.

## Cleanup

See [`cleanup.md`](cleanup.md) for how orphaned apps' volumes — and stale volumes on apps that are still deployed — get discovered (by the `homelab.app` label) and removed. For deleting a single file inside a volume that's staying in place, see [`volume-maintenance.md`](volume-maintenance.md) instead.
