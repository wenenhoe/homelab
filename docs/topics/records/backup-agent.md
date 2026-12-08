# Backup Agent: Service Record

The per-host container that archives each backed-up app's volumes, encrypts them and uploads them to SeaweedFS on a schedule; it runs on every host with a non-empty `backup_plan`. The design is in [`backup.md`](../disaster-recovery/backup.md); the catalog's facts are in the [coverage table](https://wenenhoe.github.io/homelab/dr-coverage/).

## Dependencies

- Needs SeaweedFS on `storage` and the host's own path-scoped S3 credential, which comes from OpenBao through the host's `seaweedfs_s3_*_key` variables.
- Needs the other apps' volumes, which it mounts read-only as external volumes, so it deploys after them (Play 8 of `deploy.yaml`).
- Needs a `docker-socket-proxy` sidecar with the Docker socket mounted read-only when an app on the host is stopped during its backup.
- Needs the backup GPG public key (`ansible/files/backup-gpg-public-key.asc`) and the Telegram bot token for its failure notices.
- Needed by `cloud-sync`, which relays what it uploads, and by every app restore.

## Data

- No volume of its own. Its stack directory under `compose_deploy_dir` holds the generated files: the schedules in `conf.d` (mode `0600`, each with the host's S3 secret key), `.env` (mode `0600`, with the Telegram token), the GPG public key, the notification template and the proxy's rules file.
- It reads every backed-up volume and writes encrypted archives to SeaweedFS; it keeps none locally.

## Exposure

- It publishes no port. The agent and the proxy share a private bridge network, and the proxy listens on it only.
- The proxy admits `HEAD`/`GET /_ping`, `GET /version`, `/info` and `/containers/json`, and `POST` start and stop of a container by its full id; everything else gets a 403 ([ADR 0004](../../decisions/0004-container-access-to-the-docker-api/revision-001.md)).
- Both containers drop every capability; the agent adds back `DAC_READ_SEARCH` to open files other users own. The rules file is deployed to every host that runs the agent, whether or not the proxy is started.

## Threat model

- A compromised agent holds the host's own write credential for its path in SeaweedFS and the public key, so its reach in SeaweedFS is that host's own path, and it cannot decrypt any archive ([`backup.md`](../disaster-recovery/backup.md#encryption)).
- Through the proxy it can stop and start containers by id, which is the capability the stop-during-backup apps need; it cannot create, exec into or read a container.
- The `.env` and schedule files are readable only by the deploy user and root.

## Observability

- A schedule's failure sends a Telegram notice naming the app, through the agent's notification template.
- A host-side freshness check runs on a timer, pushes a heartbeat to Gatus only when every app's newest archive is fresh, and alerts on Telegram when it fails ([`gatus.md`](../monitoring/gatus.md)).
- Unknown: what notices the proxy stopping while the agent still runs; check by stopping it on one host and watching for a failed stop-during-backup run.

## Disaster recovery

Not backed up: it has no `backup` entry and holds no data of its own. A redeploy restores it from the repository and OpenBao. Acceptable loss: none. Acceptable downtime: the time to redeploy the host's stack, since archives already uploaded stay in SeaweedFS and a missed schedule shows as a stale archive by the freshness check.

## Lifecycle

- Upgrade: bump the pinned images in `docker/backup-agent/compose.yaml.j2` and deploy.
- A deploy that changes a schedule, the key, the notification template or the rules file recreates the service that mounts it.
- Removal: a host that drops its last backed-up app also drops the `backup-agent` entry from its `compose_apps`, which `app_catalog_rules` requires, and cleanup then removes the stack.
