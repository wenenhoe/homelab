# Restore: Recovering from a Backup

For the backup design this restores from — encryption, what's covered —
see [`backup.md`](backup.md), and [`backup-threat-model.md`](backup-threat-model.md) for the threat model it's built against.

`playbooks/restore.yaml` wraps `ansible/roles/restore`: extracts a
decrypted archive into one or more named volumes, stopping and
redeploying the app's compose stack around it. It's a single play
(`hosts: managed_hosts`, validation `delegate_to: localhost` inline) —
splitting validation into a separate controller-only play silently skips
it under `--limit <group>`. For the same reason it can't
`import_playbook` the secrets bootstrap; pass it as a separate file on
the command line instead (see below).

## Safety gates

Two gates block the destructive steps, each covered by a
[Molecule scenario](../testing/molecule-testing.md) asserting the actual side effect
(container `StartedAt`, volume content), not just exit code:

- **Required vars** — `restore_app`, `restore_archive_local_path`,
  `restore_volumes`, and the archive existing on the controller.
- **Human confirmation** — a `pause` prompt. `restore_confirm` is a
  three-state signal (undefined → real prompt; `true`/`false` → `-e`-only,
  deterministic) so automated runs without a tty fail closed by default.

## Running a restore

A single app is restored with `restore_all.py --only`, which finds the app's
newest signed archive, [verifies its signature](#signature-check), decrypts it and
runs the playbook below for it. It is the same download, check and decrypt as
[a batch](#batch-restore-all-apps-disaster-recovery-scenario), narrowed to the apps it names. Run it from the repository
root on the controller:

```sh
# paste alone; it waits for the app's name
read -r -p 'app: ' app
```

```sh
python3 ansible/scripts/restore_all.py --only "$app"
```

It prints the object it chose, how its signature was checked and any newer archive it
skipped, and asks for `yes` before it touches anything. The plaintext is deleted when the
restore ends, whatever the outcome.

### Running the playbook directly

`playbooks/restore.yaml` applies whatever decrypted archive it is given and checks no
signature, so an archive decrypted by hand is applied unverified. Use it directly only for
an archive `restore_all.py` has already verified, such as the one a
[fire drill](fire-drill.md) keeps. It needs the app, the archive path and the volumes:

```sh
# paste alone; it waits for the decrypted archive's path
read -r -p 'archive: ' archive
```

```sh
# from ansible/; asks for yes before it touches anything
ansible-playbook playbooks/bootstrap-secrets.yaml playbooks/restore.yaml \
  -i inventory/inventory.yaml -i inventory/tofu-hosts.yaml --limit services,localhost \
  -e "{\"restore_app\": \"kms\", \"restore_archive_local_path\": \"$archive\", \"restore_volumes\": [\"kms_data\"]}"
```

Pass the three variables as **one JSON-object `-e` argument**. With separate
`key=value` pairs (`-e restore_volumes='["kms_data"]'`) the value stays a string:
Ansible parses `-e` as JSON only when the whole argument is a JSON object. The
confirmation prompt then spells the volume name out character by character, so read
it before typing `yes`. A run with `restore_confirm` set shows no prompt to read.

Each archive holds exactly one app (one schedule = one app — see
[Architecture in `backup.md`](backup.md#architecture)),
so `restore_volumes` only ever needs to list that one app's own volumes.

The private key never touches a homelab host: the archive is decrypted on the controller.
If `storage` itself is lost, `restore_all.py` reads the same objects from R2, B2 or OCI,
whichever of the app's `cloud_targets` has them, because `cloud_sync` copies them verbatim
together with their signatures. `cloud_sync_targets` in `host_vars/storage.yaml` names each bucket;
keep a note of the buckets and regions somewhere that survives losing `storage`.

### Manual steps first

`restore_all.py` needs the secrets store, so it cannot fetch the `step-ca` archive a rebuilt
`security` host needs before any secret is reachable. That archive is fetched, verified and
decrypted by hand, and the check is the same one the helper makes:

1. Pull the object and its `<object>.sig` from the `homelab-backups` bucket, normally from SeaweedFS
   (filer UI, or an S3 client against `https://s3.store.{{ lan_domain }}`), or from R2, B2 or OCI
   when `storage` is lost, through that provider's console or CLI.
2. Verify the signature from the repository root, against the line for the host that wrote the archive:

   ```sh
   # paste alone; it waits for the host that wrote the archive, the instant in the object's name converted to UTC
   # (YYYYMMDDHHMMSSZ, for example 20260901120000Z), then the paths of the object and its signature
   read -r -p 'host: ' host; read -r -p 'archive time (UTC): ' stamp; read -r -p 'encrypted archive: ' enc; read -r -p 'signature: ' sig
   ```

   ```sh
   # prints a line starting "Good" and exits 0 only for the pinned host's key; on any other output stop
   ssh-keygen -Y verify -f ansible/roles/restore_discovery/files/allowed_signers -I "$host" -n homelab-backup -O verify-time="$stamp" -s "$sig" < "$enc"
   ```

3. Decrypt it into a plain `.tar.gz` (`.tar` for an app with `compression: none`):

   ```sh
   # gpg may ask for the passphrase; the plaintext goes to your home directory, mode 0600
   archive="$HOME/$(basename "$enc" .gpg)"
   (umask 077; gpg --output "$archive" --decrypt "$enc")
   ```

4. Point `restore_archive_local_path` at that file, as above, and delete it once the restore is
   confirmed:

   ```sh
   shred -u "$archive"
   ```

## Signature check

Every archive is checked before gpg reads it
([ADR 0079 (Backup archive authenticity)](../../decisions/0079-knowing-a-backup-archive-came-from-its-host/revision-000.md)).
Each backup host signs its archives ([`backup.md`](backup.md#archive-signing)), and the check
is `ssh-keygen -Y verify` of the downloaded `.gpg` object and its `.sig` against the line for
the app's host in
[`allowed_signers`](../../../ansible/roles/restore_discovery/files/allowed_signers), in the namespace
`homelab-backup`, at the time the archive's name stamps (`-O verify-time`). The file is read from the checkout the restore runs from and never from
the archive store, so a bucket cannot vouch for its own objects.

- **Only a signed archive is a candidate.** A `.sig` is never an archive, and a newer archive with no
  `.sig` beside it is skipped and named in the summary. A signature that arrives late therefore costs
  a restore in that window the previous signed archive and nothing else.
- **The newest candidate failing the check stops that app's restore.** The error names the object and
  the reason, and no older archive is chosen in its place, from the same source or another. An archive
  altered after it was signed, signed by another host's key (including one filed under this host's
  prefix), signed by a key that is not pinned or signed for another namespace fails the same way.
- **A retired key still verifies what it signed.** A replaced host's old line carries `valid-before`,
  the replacement time ([`backup.md`](backup.md#replacing-a-hosts-key)), and the check is made at the
  time in the archive's name, read in the host's own timezone. An archive stamped before that time
  verifies against the old line, and one stamped after it fails with `key has expired`.
- **A host with no line in `allowed_signers` is refused**, as is a restore when the file is missing.
  After the first deploy of a host, pin its key first ([`backup.md`](backup.md#pinning-a-hosts-key)).
- **An archive written before signing** has no `.sig`. `--allow-unsigned OBJECT` lets that exact
  object through, is repeatable and takes the full object name. The summary shows it as
  `unsigned (named with --allow-unsigned)`, the audit log records it, and a name no app chose
  stops the run before anything is restored. It matches the whole object name: a prefix, a name without
  its `.gpg` suffix or a glob lets nothing through. The override does not cover a newer archive it does not
  name, and an archive that has a signature is still verified. Use it only until the retention window
  has passed.

### What the playbook does

In order:

1. Copies the archive to the target host.
2. Stops the app.
3. Extracts into a scratch volume.
4. Matches each name in `restore_volumes` against the archive's
   directory structure. A name the archive lacks stops the run before any
   volume is emptied.
5. Copies it over the live volume.
6. Cleans up and redeploys.

A failure after step 1 still removes the copied archive and the scratch volume.

It pauses for `yes` before touching anything.

For `lldap` (multiple volumes in one archive), same rule — one
JSON-object `-e`:

```sh
-e '{"restore_volumes": ["lldap_data", "lldap_certs"]}'
```

## Batch restore (all apps, disaster-recovery scenario)

`ansible/scripts/restore_all.py` is a thin orchestrator over the per-app restore
above, for losing `services`, `security` or `play` outright. It finds each app's
latest signed backup, verifies and decrypts it and calls the same `restore.yaml` once per app,
so the per-app gates still apply. `--only` narrows it to one app, which is the single-app restore.

In scope is every app with a `backup:` key in `app_catalog.yaml`, the same test
`backup_agent` uses. To keep a backed-up app out of batch runs, add it to
`restore_discovery_excluded_apps` in
`ansible/roles/restore_discovery/defaults/main.yaml`.

```sh
python3 ansible/scripts/restore_all.py            # interactive: one batch summary, one 'yes'
python3 ansible/scripts/restore_all.py --yes      # unattended (fire-drill automation, etc.)
python3 ansible/scripts/restore_all.py --host security --skip step-ca   # one rebuilt host
```

| Option | Effect |
| :--- | :--- |
| none | Every host's apps: the lost-everything case |
| `--host` | That host's apps only. Use it after a rebuild, since a restore stops and overwrites live apps. Repeatable |
| `--skip` | Leaves an app out, such as `step-ca` on a rebuilt `security`, restored by hand before `deploy.yaml` could run. Repeatable |
| `--only` | Restores only the named apps: the [single-app restore](#running-a-restore). Repeatable |
| `--allow-unsigned` | Lets one named archive with no signature through, for one written before signing ([signature check](#signature-check)). Repeatable |
| `--yes` | Skips the batch confirmation |
| `--check` | Read-only: lists each app's newest backup on every source with its age, and exits non-zero when an app has no source within `--max-age-hours` (30). Also warns, without failing, when an archive's modification time is over an hour from the instant its name stamps |

A name the manifest does not hold stops the run before discovery, as does a
selection that leaves nothing. The summary names the hosts in scope before the
single `yes`. `step-ca` gates the batch only when the run covers it.

Run it on the controller only, the same trust requirement as everything in
[the backup threat model](backup-threat-model.md): the GPG private key has to be
there and decryption has to work without a prompt (gpg-agent already unlocked, or
a passphrase-less key).

What it does, in order:

```mermaid
flowchart TD
    M["Render manifest and<br/>read-only rclone.conf"] --> D["Per app: find newest archive,<br/>download, decrypt"]
    D --> C{"One batch<br/>confirmation"}
    C -->|yes| S["Restore step-ca"]
    S -->|fails| X["Abort the batch"]
    S -->|succeeds| R["Restore the other apps;<br/>a failure stops only its app"]
    R --> A["Audit log line,<br/>delete plaintext"]
```

1. Renders a controller-local manifest + a read-only `rclone.conf`
   (`ansible/roles/restore_discovery`, via
   `playbooks/restore-discovery-setup.yaml`) — app → host → volumes →
   cloud fallback target(s) → the host's `server_timezone`, in which its archive
   names are stamped, so an archive's age is read correctly — the same `app_catalog`/`host_vars`
   resolution `cloud_sync` already does for its own upload side, so the
   two can't drift apart. The rclone identities are the SeaweedFS
   `cloud-sync-reader` identity and the six cloud **read**-leaf
   credentials from `docs/topics/security/cloud-credentials/creation.md` — nothing here
   can write to SeaweedFS or any cloud target.
2. For each in-scope app: lists `seaweedfs:homelab-backups/<host>-<app>/`
   (the exact `AWS_S3_PATH` prefix `backup_agent`'s own
   `schedule.env.j2` uses). If that fails outright (SeaweedFS/`storage`
   unreachable) or lists no objects (a rebuilt `storage` with an empty
   bucket), falls back to that app's own cloud target(s) — the
   `cloud_targets` of its `backup_plan` entry, the same list
   `cloud_sync` fans out to, so a fallback only ever tries a bucket the
   app was actually relayed to. Whichever remote answers, it picks the
   newest signed object by `BACKUP_FILENAME`'s embedded timestamp (not
   directory-listing order or upload mtime), downloads it and its `.sig`,
   [verifies the signature](#signature-check) and only then `gpg --decrypt`s it. A source holding
   no signed archive is passed over for the next one; a newest candidate that fails
   verification stops that app.
3. Prints one batch summary — app / host / source (`seaweedfs` or the
   cloud target name) / object key / timestamp / how its signature was checked — for every app it
   could discover, the archives it skipped for having no signature, and lists anything it couldn't. Asks for a single
   `yes` (skipped with `--yes`). Nothing destructive has happened yet
   at this point.
4. Restores `step-ca` first via the real `restore.yaml`
   (`restore_confirm=true`, since the batch-level confirmation above
   already covers it) — `lldap`/`tinyauth` read its root cert on
   deploy (`deploy.yaml` Play 6), so a step-ca restore (or discovery)
   failure aborts the whole batch before touching anything else.
5. Restores the remaining apps, each via the same `restore.yaml` call.
   `minecraft` gets a second step afterward —
   `playbooks/restore-minecraft-world.yaml`, which runs
   `docker/minecraft/scripts/run_restore.sh -y` on `play` (see below). The
   playbook refuses to run without `-e restore_world_confirm=true`, which
   the batch passes after its own confirmation.
   A failure in any one of these is independent and doesn't block the
   rest; only step-ca's failure aborts everything.
6. Appends one line per app to
   `ansible/files/restore/audit-log.jsonl` (git-ignored, same as
   `ansible/files/secrets/`) — object key, timestamp, how its signature was checked, the archives
   skipped for having none, and outcome —
   and deletes the decrypted plaintext from its own scratch directory
   once that app's `restore.yaml` call has finished, success or not.
   Whatever is still decrypted when the run ends early (a missing
   step-ca, a declined prompt, a step-ca failure, an error or Ctrl-C) is
   deleted on the way out.

### Known limitations

**Compression:** the `restore` role reads the decrypted archive's own
leading bytes and extracts a gzip archive (`compression: gz`) or an
uncompressed tar (`compression: none`, as `minecraft` uses). An archive
that is neither, such as `compression: zst`, is refused before anything
is stopped.

**Empty listing:** `rclone lsjson` exits 0 with `[]` for a prefix with
no objects in an existing bucket, and non-zero only for a missing bucket
or an unreachable endpoint. `restore_all.py` therefore treats a failed
listing and an empty one the same way and moves on to the next remote.
An app is reported as "no objects found" only when SeaweedFS and every
cloud target of that app were unreachable or empty; the error names each
remote and which of the two it was.

Unverified: `rclone copyto`'s 20-second IO-idle timeout (not a
total-transfer cap — set in `_run_rclone`, `ansible/scripts/restore_all.py`)
could mistake a brief-but-legitimate stall on a slow or high-latency
link for a stuck download, on a large archive over a weak connection.
Worth watching for on the first real restore over anything other than
a fast LAN link.

For a fire drill proving the whole path end to end against real
infrastructure, see [`fire-drill.md`](fire-drill.md).

For `minecraft`, restoring `minecraft_backups` only gets you the on-host
`mc-backup` tar window — unpacking the newest tar into `minecraft_data`
needs `itzg/mc-backup`'s `restore-tar-backup` entrypoint as a second
step, deliberately kept out of Ansible:
`docker/minecraft/scripts/run_restore.sh` (deployed alongside the app,
see `app_catalog.yaml`), runs directly on the `play` host. For the
common case — undoing today's session from last night's on-host
snapshot — that script alone is the whole restore, no backup archive
or the `restore` role involved at all. It checks that the newest tar
reads cleanly, asks for a second confirmation (skipped by `-y`), stops
the stack, deletes everything in `minecraft_data` and unpacks the tar
into it. The delete is part of the restore: `restore-tar-backup` only
extracts into an empty directory. If the restore fails after the delete,
the stack stays stopped rather than starting an empty world; fix the cause
and run the script again. Run it after this playbook only
when `minecraft_backups` itself needed reconstituting first (host disk
loss). See the script's own header for both usages.
