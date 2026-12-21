# Backup — Off-host and Cloud Copies

A separate VM (`storage`) runs
[SeaweedFS](https://github.com/seaweedfs/seaweedfs) as a self-hosted
S3-compatible target. One [`offen/docker-volume-backup`](https://github.com/offen/docker-volume-backup)
agent per host (`backup_agent` role) pushes GPG-encrypted archives of
selected named volumes to SeaweedFS — nothing else. Cloud coverage
(Cloudflare R2 / Backblaze B2 / OCI Object Storage) is a separate
`cloud_sync` role running only on `storage`, reading those same
already-encrypted objects out of SeaweedFS and copying them onward — see
[`backup-threat-model.md`](backup-threat-model.md) for why it's designed this way, "What's backed up"
for SeaweedFS coverage, and [`cloud-sync.md`](cloud-sync.md) for how the
cloud leaf works.

S3 credential generation/rotation is covered in [`secrets.md`](../security/secrets.md),
not here.

OpenBao's own backup/restore uses a different mechanism entirely (a
raft snapshot, not this volume-backup pipeline) — see
[`backup-restore.md`](../security/openbao/backup-restore.md).

Getting data back is [`restore.md`](restore.md); proving that path works end
to end is [`fire-drill.md`](fire-drill.md).

## Architecture

```mermaid
flowchart LR
    V["App volumes<br/>on each app host"] -->|"backup-agent:<br/>encrypt, upload"| S["SeaweedFS<br/>on storage"]
    S -->|"cloud-sync:<br/>copy --immutable"| C["R2, B2, OCI"]
```

- Each app declares its volumes under the `backup:` key of its `app_catalog`
  entry. The agent has no per-app logic.
- One `docker-volume-backup` container per host runs one schedule per app, always
  to SeaweedFS. Each run tars and uploads the whole of that app's volumes (no
  delta sync), so a schedule's cost grows with its own app only. Schedules are
  independent, so there are no retention or cron conflicts to validate.
- A deploy that changes a schedule file, the public key or the failure template
  recreates the agent, through the `compose` role's label holding a checksum of
  the files a service mounts read-only ([`volumes.md`](../deploy/volumes.md#files-mounted-read-only-from-the-stack-directory)).
- The agent is the `backup-agent` app: its compose file and rules file are under
  `docker/backup-agent/`, each backup host lists it in `compose_apps`, and the
  `backup_agent` role deploys it through the `compose` role as a self-managed
  app, after rendering the files the stack mounts. The compose file is a
  template, since the mounted volumes differ per host.

### Stopping an app for a snapshot

An app that must be stopped for a consistent snapshot sets two things, and the
role renders the third:

| Where | Setting |
| :--- | :--- |
| The app's compose service | Label `docker-volume-backup.stop-during-backup=<app-name>`: its own name, not a shared `true` |
| The app's `app_catalog.yaml` entry | `backup.stop_during_backup: true` |
| The app's schedule file (rendered) | `BACKUP_STOP_DURING_BACKUP_LABEL=<app-name>` |

The label match is scoped per schedule file, not per container: backing up app A
never stops app B, although all schedules share one container.

### Docker API access

The agent reaches the Docker API through a `docker-socket-proxy` sidecar, added
only when some app on the host needs stopping. The sidecar runs the stock image
with no capability flags; the stack mounts `docker-api-rules.cfg` read-only over
the image's `haproxy.cfg.template`. The file is deployed to every host that runs
the agent, whether or not the proxy is. Editing it recreates the container,
through the same label.

| Method | Paths passed, with or without an API version prefix |
| :--- | :--- |
| `GET` | `/_ping`, `/version`, `/info`, `/containers/json` |
| `POST` | `/containers/{id}/start` and `/stop`, for a full 64-character lower-case id |

Every other call gets a 403, so the agent cannot create, exec into, kill, update
or delete a container, or read a container's environment, files or logs. See
[ADR 0004 (Docker API access)](../../decisions/0004-docker-api-access.md)
for why Docker API access goes through a scoped proxy instead of the socket.

**Known limitation (single operator, trusted LAN):** the grant has no
per-container ACL. The proxy can start or stop any container on the host by id,
and list every container with its labels. Only `docker-volume-backup`'s label
match scopes a schedule to its own app.

### Container privileges

The agent runs as root with every capability dropped except `DAC_READ_SEARCH`,
and `no-new-privileges`. Every volume is mounted read-only; the capability lets it
open the schedule files the deploy user owns and the files each app's user owns,
so `DAC_OVERRIDE` is not needed. The proxy sidecar drops every capability, adds
none back and sets `no-new-privileges`. See
[Container hardening](../deploy/adding-an-app.md#container-hardening).

## Archive signing

Each backup host signs its own archives, so a restore can tell an archive that
host wrote from an object someone else put under its prefix
([ADR 0079 (Backup archive authenticity)](../../decisions/0079-backup-archive-authenticity.md)).

- The `backup_agent` role generates an Ed25519 key on the host the first time it
  runs, at `/etc/backup-signing/id_ed25519`, readable by root only. It is in none of
  the directories the agent container mounts, and the role never reads the private half
  back; only the public half is read, and the role prints it as an `allowed_signers` line.
- `sign-archives.timer` runs every ten minutes and starts `sign-archives.service`, a
  root script on the host. For each app it lists `<host>-<app>/` and signs each
  archive that has no `.sig` beside it, provided the agent's log (`docker logs
  backup-agent`) shows it stored that object in S3 and the bucket holds one version
  of it. It downloads that archive through the host's own SeaweedFS identity,
  signs the bytes stored with `ssh-keygen -Y sign -n homelab-backup`, and uploads
  `<archive>.sig` to the same prefix. The signature therefore covers the encrypted
  `.gpg` object, which a restore verifies before it decrypts.
- The download lands in a directory made under `/var/tmp`, on disk. `/tmp` is a tmpfs
  on these hosts, so an archive downloaded there takes its size from RAM: Minecraft's
  is about 1.8 GB on a 4 GB host with no swap, and the kernel's out-of-memory killer
  ended the game server on every run. The unit's rclone is told not to check the bucket
  (`RCLONE_S3_NO_CHECK_BUCKET`), because the host's identity is scoped to its prefix, the
  check is refused and rclone then attempts `CreateBucket`, which fails every upload.
- A `.sig` whose archive is no longer listed is deleted, and one whose archive is
  listed never is. The agent still prunes archives alone, and a failed listing ends
  that app's pass without deleting anything. An object the log does not show is skipped
  and named in the journal without failing the unit, because the freshness check
  reports it. An object with more than one version is never signed and fails the
  unit. A run that could not list, download, sign, upload or delete fails the unit, whichever archive it was on, and `telegram-notify-backup-signing` alerts.
- The freshness check alerts on an archive left without a `.sig` past the grace period
  ([the freshness check](../monitoring/gatus.md#the-backup-freshness-check)), which is one hour
  by default (`backup_agent_unsigned_alert_minutes`).
- A `.sig` is not an archive: the freshness check leaves `*.sig` out of what it counts,
  and a restore never picks one. A restore chooses only an archive with a `.sig` beside it and
  verifies the signature before it decrypts ([`restore.md`](restore.md#signature-check)).
- `cloud_sync` copies the whole prefix, so a `.sig` travels with its archive.

### Pinning a host's key

A host's archives are only trusted once its public key is in the repository. After a
deploy that first runs the role on a host, the role prints the line for that host, in the
form `<host> namespaces="homelab-backup" ssh-ed25519 <key>`, in its
`Show the allowed_signers line to pin` task. Add the line to
[`allowed_signers`](../../../ansible/roles/restore_discovery/files/allowed_signers) through a
pull request. Until it is there a restore of that host's archives refuses, and
`test_backup_plan.py` fails for a host with a backup schedule and no current line in the file, so a
new backup host cannot merge without its key. A line for a retired key does not count.

### Replacing a host's key

A rebuilt or replaced host generates a new key the first time the role runs on it, so it has a new
line to pin. Keep the old line and add `valid-before` to its options, set to the time the
replacement took over in UTC, as `YYYYMMDDHHMMSSZ`. The options of one line are separated by a
comma, in one field:

```text
services namespaces="homelab-backup",valid-before="20260901180000Z" ssh-ed25519 <old key>
services namespaces="homelab-backup" ssh-ed25519 <new key>
```

A restore judges a key at the time the archive's name stamps
([`restore.md`](restore.md#signature-check)), so an archive the old key signed before that time still
verifies, and one stamped after it does not, so a retired key that leaks cannot vouch for a new
archive. Set the time after the last archive the old host wrote. The new key has no lower bound, so
it also verifies an older archive the new host signed after taking over the prefix. A key that is
suspected exposed is replaced the same way, with the time set before the exposure; archives it
signed since are unverified ([ADR 0079](../../decisions/0079-backup-archive-authenticity.md)). A replaced or rebuilt host gets a new key and a new line.

## Storage host

SeaweedFS runs single-node (`weed server -filer -s3`) — sufficient for "a
copy exists off-host," not HA for the backup target itself.

- **Filer web UI** (`https://filer.store.{{ lan_domain }}`) — human-facing,
  Caddy + Tinyauth + TLS like every other app, and read-only: the route
  registers `read_only: true`, so Caddy answers anything but `GET` and
  `HEAD` with 405. Writes and deletes go through the S3 API's scoped
  identities only.
- **S3 API** (`https://s3.store.{{ lan_domain }}`) — machine-facing only.
  Registered `auth: false` (Tinyauth's forward-auth needs an interactive
  redirect a non-interactive S3 client can't complete). Auth is instead
  the per-identity S3 SigV4 keypairs in
  `docker/seaweedfs/configs/s3-identity.json.j2` — one
  bucket-admin identity (`Admin:<bucket>`, every action on the bucket, held only
  by `storage`), one narrow, path-scoped
  identity per `backup_agent` host, and one bucket-wide but read-only
  identity for `cloud_sync`'s own relay-outward reads. See
  [`backup-threat-model.md`](backup-threat-model.md) for why, and the [SeaweedFS S3 Configuration
  wiki](https://github.com/seaweedfs/seaweedfs/wiki/S3-Configuration) to
  adjust the scoping.
- **Admin and worker** — `seaweedfs-admin` and `seaweedfs-worker` run in the
  server's network namespace, so the admin listens on loopback only and no
  Caddy route reaches it. The worker serves the `s3_lifecycle` and `vacuum`
  jobs. A container keeps the namespace of the server container it started
  beside, so each exits when the master stops answering on localhost and its
  restart policy starts it in the server's current namespace after the server
  restarts in place. One bucket-wide lifecycle rule, declared by `seaweedfs_bucket`, gives
  the worker its work; see [Bucket creation](#bucket-creation).

## Bucket creation

SeaweedFS does not auto-create a bucket on first `PUT`, even with
`Admin`-scoped credentials. `ansible/roles/seaweedfs_bucket` creates it
explicitly (Play 5 in `deploy.yaml`, `storage` only, after SeaweedFS
deploys and before `backup_agent` runs). Kept out of `backup_agent` itself
since bucket creation is a one-time storage-side concern.

The role declares the bucket with versioning and Object Lock, with a default
retention in compliance mode of `backup_defaults.retention_days`, the same
window every app's retention is held to (`test_backup_plan.py` fails an app that
keeps archives for less). The default retention stamps every new object, a
multipart upload included, and compliance binds every S3 identity: a delete of a
locked version by its id is refused for the host that wrote it and for the
bucket-admin identity alike, and no identity holds an action that sets or bypasses
retention. Each agent still prunes by retention (see "What's backed up") with a
plain delete, which on a versioned bucket adds a delete marker and keeps the
archive as a noncurrent version. One lifecycle rule on the bucket removes a version
a day after it became noncurrent, a delete marker with nothing behind it, and a
multipart upload left open for a day. The worker runs it once a day and skips a
version whose lock has not ended, so an archive's data is removed only after its
prune and its lock are both over: about the retention window plus two days.

The S3 module refuses to turn Object Lock on for a bucket that exists, so the role
fails on a bucket made before it declared the lock, which includes the live one. Run the conversion below
once, then deploy: the module turns versioning on before it refuses the lock, so a
deploy on an unconverted bucket leaves it versioned and unlocked, where a prune frees
nothing. A rebuilt `storage` host creates the bucket with the lock and
needs no conversion. Archives written before the conversion carry no lock and
age out as they do now.

### Lifecycle checks

`seaweedfs_bucket`'s `signals` tasks (Play 5, after the bucket) install two hourly
systemd timers on `storage`. Each check pushes its Gatus heartbeat only when it finds
nothing wrong, so a problem is the silence of `seaweedfs-lifecycle` or
`seaweedfs-free-space`, which alerts to the `backups` topic within three hours
([`gatus.md`](../monitoring/gatus.md)).

- **`seaweedfs-lifecycle-check`** fails when a version has been noncurrent for more than
  48 hours, counted from the delete marker or newer version that superseded it. The
  rule's day and the worker's daily run explain two days; the lock has ended by then
  because no app keeps archives for less than the lock window. It also fails when a
  delete marker is the only entry left for its key and is more than 96 hours old: a prune
  writes the marker, the key's last version goes a day later at the worker's next run
  and the marker on the run after, so three days at the longest, with a day over. A
  marker that stays means the job removes versions and not markers. Either way the worker
  has stopped or the job is failing, or the version's lock had not ended when the worker
  reached it: the check's line for a version ends with `locked until <time>` or
  `lock ended <time>`, and `docker logs seaweedfs-worker` shows the worker.
- **`seaweedfs-free-space-check`** fails when the filesystem holding the data volume has
  less than 20% free, the point at which Beszel's disk alert also fires. Clear space or
  grow the disk before the volume fills, since a full volume stops every backup.

Nothing checks the `vacuum` job. It reclaims space inside the volume files, and it stops with
the worker, which the lifecycle check catches. A vacuum job that fails while the worker runs
shows up only as the free-space check's silence, once the volume is below 20% free.

`seaweedfs_bucket_noncurrent_max_age_hours`, `seaweedfs_bucket_lone_marker_max_age_hours`
and `seaweedfs_bucket_min_free_percent` set the limits in the role's defaults.

### Clearing a version the check reports

A version whose line says `lock ended` is held by nothing, and one that says `locked until`
is not removable yet: the server refuses a delete of a locked version, whoever asks. Delete
a version whose lock has ended by its `VersionId`, with the bucket-admin identity's keys in
a `0600` env file made as [Converting a bucket](#converting-a-bucket) describes, in the same
shell. Deleting a key's last version leaves its delete marker alone, which the check reports
once it is 96 hours old, and the marker is deleted by its `VersionId` the same way.

List what the last run reported, and read it before deleting:

```sh
# on storage: same shell as the env file
list=$(mktemp)
sudo journalctl -u seaweedfs-lifecycle-check.service --since "3 hours ago" -o cat | sed -n 's/^\(.*\) (\([0-9a-f]\{32\}\)) has been noncurrent.*lock ended.*/\1 \2/p' | sort -u > "$list"
wc -l < "$list"; cat "$list"
```

```sh
# on storage: same shell; deletes each version listed above
bucket=homelab-backups
IMG=amazon/aws-cli:2.43.3@sha256:60216609894490414bd7b7e59738bd5fccbc885d131dd2d862c704766307c25d
while read -r key vid; do
  docker run --rm --network caddy-proxy --env-file "$env_file" --env AWS_DEFAULT_REGION=us-east-1 \
    --cap-drop ALL --security-opt no-new-privileges:true --read-only \
    "$IMG" --endpoint-url http://seaweedfs:8333 s3api delete-object \
    --bucket "$bucket" --key "$key" --version-id "$vid" && echo "deleted $key"
done < "$list"
```

Run the check again:

```sh
# on storage: same shell
sudo systemctl start seaweedfs-lifecycle-check.service
```

If it now reports delete markers with nothing behind them, write those into `$list` the same
way, with `has been a delete marker with nothing behind it` in place of the pattern above,
and delete them with the second block. Remove the list and the env file last:

```sh
# on storage: same shell
rm -f "$env_file" "$list"; unset env_file list
```

### Converting a bucket

First check that the volume has free space for four days of every app's archives:
the two days the lifecycle adds after a prune, and the two a stopped worker goes
unnoticed ([ADR 0081](../../decisions/0081-on-site-archive-deletion.md)).

On `storage`, with the admin identity's keys in a `0600` env file that is removed
afterwards, through the S3 API on the `caddy-proxy` network. The keys are read from
the rendered identity file so they are never typed or shown:

```sh
# on storage: paste alone
umask 077
env_file=$(mktemp)
sudo python3 -c 'import json,sys; c=next(i for i in json.load(open(sys.argv[1]))["identities"] if i["name"]=="seaweedfs-bucket-admin")["credentials"][0]; print(c["accessKey"]); print(c["secretKey"])' /opt/stacks/seaweedfs/s3-identity.json | { read -r ak; read -r sk; printf 'AWS_ACCESS_KEY_ID=%s\nAWS_SECRET_ACCESS_KEY=%s\n' "$ak" "$sk" > "$env_file"; }
```

Versioning first, then the lock with its default retention. `window` is
`backup_defaults.retention_days`:

```sh
# on storage: same shell as the block above
bucket=homelab-backups
IMG=amazon/aws-cli:2.43.3@sha256:60216609894490414bd7b7e59738bd5fccbc885d131dd2d862c704766307c25d
docker run --rm --network caddy-proxy --env-file "$env_file" --env AWS_DEFAULT_REGION=us-east-1 \
  --cap-drop ALL --security-opt no-new-privileges:true --read-only \
  "$IMG" --endpoint-url http://seaweedfs:8333 s3api put-bucket-versioning \
  --bucket "$bucket" --versioning-configuration Status=Enabled
```

```sh
# on storage: same shell; window is backup_defaults.retention_days
window=7
docker run --rm --network caddy-proxy --env-file "$env_file" --env AWS_DEFAULT_REGION=us-east-1 \
  --cap-drop ALL --security-opt no-new-privileges:true --read-only \
  "$IMG" --endpoint-url http://seaweedfs:8333 s3api put-object-lock-configuration \
  --bucket "$bucket" --object-lock-configuration \
  "ObjectLockEnabled=Enabled,Rule={DefaultRetention={Mode=COMPLIANCE,Days=$window}}"
```

A compliance default cannot be undone for an object that has it, and lowering it
affects only later uploads, so check `window` before running the block. Read the
result back, then remove the file:

```sh
# on storage: same shell
docker run --rm --network caddy-proxy --env-file "$env_file" --env AWS_DEFAULT_REGION=us-east-1 \
  --cap-drop ALL --security-opt no-new-privileges:true --read-only \
  "$IMG" --endpoint-url http://seaweedfs:8333 s3api get-object-lock-configuration --bucket "$bucket"
```

```sh
# on storage: same shell
rm -f "$env_file"; unset env_file
```

The next archive of each app carries the lock. The `converted_bucket` scenario
runs these two calls and then the role, which changes nothing.

## Encryption

Archives are GPG-encrypted (`GPG_PUBLIC_KEY_RING_FILE`) with an asymmetric
keypair: hosts hold only the public key; the private key stays offline and
is never on any homelab host, so a compromised host can't decrypt existing
backups.

The output is binary OpenPGP, the agent's default. Setting `GPG_OUTPUT` to
`armored` makes it base64 text, about a third larger. `gpg -d` reads either
form, so restore does not depend on which one an archive has.

`ansible/files/backup-gpg-public-key.asc` is the public half of the live
backup key. Show its fingerprint with:

```sh
gpg --show-keys --with-fingerprint ansible/files/backup-gpg-public-key.asc
```

Replacing the file only affects archives written afterwards: every archive
already in SeaweedFS or a cloud target stays encrypted to the old key, so
the old private key has to be kept for as long as any of them is
retained.

### Generating a keypair

Only needed for a first deploy or to rotate the key.

Run on your own workstation, never on `storage` or an app host:

```sh
# paste alone; answer its questions: RSA and RSA, size 4096, expiration 0
gpg --full-generate-key
```

```sh
# note the hex string after "rsa4096/"
gpg --list-secret-keys --keyid-format=long
```

```sh
# paste alone; it waits for that hex string
read -r -p 'key id: ' key_id
```

```sh
# from the repo root; the private key goes to your home directory, not the checkout
gpg --armor --export "$key_id" > ansible/files/backup-gpg-public-key.asc
(umask 077; gpg --armor --export-secret-keys "$key_id" > ~/homelab-backup-private.asc)
```

Store `~/homelab-backup-private.asc` offline (password manager, offline USB)
with a redundant copy — losing it makes every backup unrecoverable.

## What's backed up

| Host | App → volumes | Stopped during backup | Retention | Cloud targets |
| :--- | :--- | :--- | :--- | :--- |
| `services` | `kms` → `data` | yes (`kms`) | 7 days | R2, B2 (default) |
| `services` | `wastebin` → `data` | no | 7 days | R2, B2 (default) |
| `security` | `beszel-hub` → `data` | yes (`beszel-hub`) | 7 days | R2, B2 (default) |
| `security` | `tinyauth` → `data` | yes (`tinyauth`) | 7 days | R2, B2 (default) |
| `security` | `lldap` → `data`, `certs` | no | 7 days | R2, B2 (default) |
| `security` | `step-ca` → `data` | yes (`step-ca`) | 7 days | R2, B2 (default) |
| `play` | `minecraft` → `backups` only | no | 7 days | OCI (override) |

Apps without a `backup:` key in `app_catalog.yaml` are out of scope.
Every app above lands in SeaweedFS directly (`backup_agent`, per-host,
nightly); "Cloud targets" is what `cloud_sync` (storage-only, see
[`cloud-sync.md`](cloud-sync.md)) additionally relays it to, on its own
separate schedule. A failed run alerts to Telegram — see
[`telegram-notifications.md`](../monitoring/telegram-notifications.md).

Schedule, retention, compression and whether the app is stopped come from
`backup_defaults` (`group_vars/all/main.yaml`) unless the app's own
`backup:` block sets them; see
[`adding-an-app.md`](../deploy/adding-an-app.md#2-register-it-in-app_catalog).

Why some apps differ:

- **`lldap` is never stopped.** It is the auth backend, so stopping it takes login
  away from every app behind Caddy and Tinyauth, a bigger blast radius than the
  SQLite consistency risk it would guard against.
- **`minecraft` is not stopped and sets `backup.compression: none`.**
  `itzg/mc-backup` already quiesces the world over RCON and gzips the archive that
  the agent mounts (`docker/minecraft/compose.yaml.j2`). The other apps are raw
  volume data and use the `gz` default.

If a restore ever turns up a corrupt SQLite or LDAP file for `wastebin` or
`lldap`, add `stop_during_backup: true` and the matching label
([above](#stopping-an-app-for-a-snapshot)).

## Running a backup now

Only the nightly schedule starts a backup. To take one outside it, run
`backup` inside the agent container with one app's schedule file as the
environment, as the deploy user on that app's host, from the
`backup-agent` directory under `compose_deploy_dir`:

```sh
# paste alone; it waits for the app's name
read -r -p 'app: ' app && docker exec --env-file "conf.d/$app.env" backup-agent backup
```

One schedule file is one app and one archive. To back up every app on the
host, stopping at the first failure:

```sh
for f in conf.d/*.env; do docker exec --env-file "$f" backup-agent backup || break; done
```

The environment has to come from `--env-file`. The container's own
environment holds only the settings shared by every schedule (`.env`), so
a bare `docker exec backup-agent backup` has no bucket and no
`BACKUP_FILENAME`: it archives `/backup`, every app's volumes in one
archive, and uploads nothing. Sourcing the file in the container's shell,
as the upstream docs describe, fails on the `{{ .Extension }}` in
`BACKUP_FILENAME`; the variable stays unset and the archive is named
`backup-<timestamp>`, which restore discovery does not recognise (it
matches `<host>-<app>-<timestamp>`). `--env-file` passes every setting
through unchanged.

- **Exit status.** The command exits non-zero when the archive is not
  created or not uploaded, and a failure alerts to Telegram like a
  scheduled run does.
- **Stopped apps.** An app marked "Stopped during backup" above is stopped
  for the run, as it is overnight.
- **Overlap.** A run that meets a running one waits for the container's
  lock, up to the agent's lock timeout (60 minutes by default), instead
  of running alongside it.
- **Pruning.** Every run also prunes archives past the app's retention.

Exit status 0 means the upload finished. To see the object, list the
host's `<host>-<app>/` prefix in the bucket, for example in the filer web
UI; the newest object is the one just taken. The freshness check cannot
confirm it, since its threshold is the app's cron period plus a buffer,
which the previous night's archive already satisfies.

The cloud copies follow on `cloud_sync`'s own schedule. To relay now, on
`storage`:

```sh
sudo systemctl start cloud-sync.service
```

The unit is a oneshot, so the command returns when the run ends and fails
if any job failed; the jobs' output is in `journalctl -u cloud-sync.service`.

OpenBao is not in this pipeline. Its snapshot is taken as
[`backup-restore.md`](../security/openbao/backup-restore.md#running-a-backup)
describes.

## S3 endpoint format

`seaweedfs_s3_endpoint` (`group_vars/all/main.yaml`) must be a
**bare hostname** (e.g. `s3.store.{{ lan_domain }}`), not a URL —
`docker-volume-backup` passes it straight into minio-go's
`AWS_ENDPOINT`, which rejects a scheme prefix (`Endpoint url cannot
have fully qualified paths`). Scheme is the separate
`seaweedfs_s3_proto` var (default `https`). `cloud_sync`'s own
`rclone.conf` is unrelated and follows the opposite convention — see
[`cloud-sync.md`](cloud-sync.md).

## Out of scope

- Off-site/cloud replication of the `storage` host's own SeaweedFS data
  store — R2/B2/OCI hold independent app-level archives, not a mirror of
  SeaweedFS's bucket.
- HA for SeaweedFS (single-node by design).
