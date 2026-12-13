# Minecraft: Service Record

A Fabric game server with a map viewer and an in-stack backup container, on `play`. The catalog's facts are in the [coverage table](https://wenenhoe.github.io/homelab/dr-coverage/); the restore is in [`restore.md`](../disaster-recovery/restore.md).

## Dependencies

- Needs the `caddy-proxy` network for the map route, five volumes (the world in `data`, the backup tars in `backups`, and the map's config, web and data volumes), the upgrade and restore scripts, and the Modrinth modpack and mod lists, which are downloaded at every start (see the threat model).
- Needed by nothing else. The `mc-backup` container quiesces the server over RCON, so it needs the server up.

## Data

- The world, player data and mods in `data`; on-host backup tars in `backups`. No credential that this record can name. The RCON port is exposed on the stack's own Docker network only, which `bluemap` (on `caddy-proxy` alone) is not on. The compose file sets no RCON password for `mc` or `backups`, so both use the image's default.

## Exposure

- The game port 25565 is published on every interface of `play`. The map viewer is reached through Caddy behind Tinyauth.
- Outbound, the server downloads mods and server software from the internet at start.
- Each container drops every capability and keeps only what its entrypoint needs; the `restore-backup` helper runs with `network_mode: none` ([`adding-an-app.md`](../deploy/adding-an-app.md#container-hardening)).

## Threat model

- Anyone who can reach port 25565 can try to join. The `mc` environment sets no online-mode, allow-list or operator variable, so the server runs on the image's defaults and port 25565 is open to whatever can reach `play`. Unknown: the effective values, which the running server's properties show. The network policy treats the only player as a VM ([`tailnet-policy.md`](../infra/tailnet-policy.md)).
- A malicious or broken mod runs inside the server container. The `mc` service downloads the `simply-optimized-up-to-date` modpack and every listed mod from Modrinth at each start, at the newest version of the type the compose file selects, which includes betas. A restart can therefore change the running mod set with no change in the repository, and the upgrade dry run only tests the set as it was at that run.
- The game version does not move unattended: `VERSION` is fixed in the compose file.

## Observability

- Beszel reports container states ([`beszel.md`](../monitoring/beszel.md)). Its alerts are set by hand in the hub and the repository declares none for `mc` or `bluemap`, so nothing alerts on an unhealthy one. Unknown: whether the hub has one.
- The `play` backup heartbeat ([`gatus.md`](../monitoring/gatus.md)) shows that the host archive ran. The freshness of the tar inside `backups` is checked only by `mc-backup`'s own container health check, which the heartbeat does not read. Nothing checks that the world loads.

## Disaster recovery

Backed up: only the `backups` volume, which `mc-backup` fills at 04:00 and the host archives at 04:30; the cloud copy goes to OCI only ([`backup.md`](../disaster-recovery/backup.md), [`cloud-sync.md`](../disaster-recovery/cloud-sync.md)). The restore has two steps: the volume restore, then `restore-minecraft-world.yaml` unpacks the newest tar into `data` ([`restore.md`](../disaster-recovery/restore.md)). Acceptable loss: up to one day of world progress, since the world is archived at 04:00 and the host copies it at 04:30. Acceptable downtime: 7 days. The second step is exercised only by the automated scenarios against a throwaway target, not by a fire drill ([`fire-drill.md`](../disaster-recovery/fire-drill.md)), and the record cites no run of it on the real tar.

## Lifecycle

- Upgrade: the upgrade script and `compose.upgrade.yaml` run a dry run first (`test-upgrade`); the version is set in the compose file. `run_upgrade.sh` runs `test-upgrade` with the candidate `VERSION`, which downloads that server jar and every listed mod and checks their dependencies, then exits without touching the world; a clean exit means the server jar and the mods resolve for that version, not that the world loads under it: the dry run has no world volume. `run_upgrade.sh` defaults to a version other than the deployed one, so pass the candidate explicitly. `mc-backup` keeps one tar (`PRUNE_BACKUPS_COUNT` is 1), so the 04:00 run after an upgrade replaces the pre-upgrade tar, and the older world is then only in the host's archives, whose retention is in [`backup.md`](../disaster-recovery/backup.md). Before the first start on the new version, copy the tar out of the `backups` volume; rolling back is that tar restored with the old `VERSION`, since a world the newer version has loaded is converted.
- Removal: delete the catalog entry and run `cleanup.yaml`; the world goes with the volumes.
- Waits on the server before the backup and map containers.
