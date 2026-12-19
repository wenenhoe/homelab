# Ansible Reference

Reference tables for everything under `ansible/`. For the `deploy.yaml`
play-by-play and role responsibilities during a deploy, see
[`deployment-flow.md`](deployment-flow.md). See
[ADR 0001 (Host config from repo)](../../decisions/0001-host-config-from-repo.md) for
why every host is Ansible-managed rather than configured by hand.

## Playbooks

| Playbook File | Inventory | Description |
| :--- | :--- | :--- |
| `playbooks/deploy.yaml` | `inventory/inventory.yaml` | Master playbook — converges the entire infrastructure: Docker install, Caddy, BIND9, and every application. See [`deployment-flow.md`](deployment-flow.md). |
| `playbooks/predeploy.yaml` | `inventory/inventory.yaml` + `inventory/tofu-hosts.yaml` | Play 1 of `deploy.yaml`, on its own: Docker, the guest agent and the stacks directory. Reads no secret, so it runs before OpenBao exists on a host whose address is generated. See [Running Play 1 alone](deployment-flow.md#running-play-1-alone). |
| `playbooks/bootstrap-security.yaml` | `inventory/inventory.yaml` + `inventory/tofu-hosts.yaml` | Brings a rebuilt `security` to where Play 0 passes, in three stages named by tag; a run with no tag changes nothing. See [Rebuilding `security`](../security/openbao/backup-restore.md#rebuilding-security). |
| `playbooks/cd-agent.yaml` | `inventory/inventory.yaml` | Provisions the CD agent host (`cd_agent`) from the operator host: `cd_agent` role, which refuses to run on the agent itself. See [`cd-agent-host.md`](cd-agent-host.md). |
| `playbooks/operator-host.yaml` | `inventory/inventory.yaml` | Configures the operator host (`operator_host`) from itself over a local connection: `operator_host` role, which refuses any machine that does not hold the host's address, then `qemu_guest_agent`. See [`operator-host.md`](../infra/operator-host.md). |
| `playbooks/egress-proxy.yaml` | `inventory/inventory.yaml` | Configures the egress proxies (`egress_proxy`) from the operator host over SSH: `egress_proxy` role, which renders the host's tier's allowlists from the inventory's one source, then `qemu_guest_agent`. See [`egress-proxy.md`](../infra/egress-proxy.md). |
| `playbooks/cleanup.yaml` | `inventory/inventory.yaml` | Tears down stacks that are deployed/running on a host but no longer listed in its `compose_apps`, with a keep/delete policy for their on-disk content and named Docker volumes. See [`cleanup.md`](cleanup.md). |
| `playbooks/maintenance.yaml` | `inventory/inventory.yaml` | Server maintenance on `patched_hosts`, one host at a time: `apt` and `fwupd` updates with reboots if required (never on a host with `patch_reboot_allowed: false`, such as `security`, since a reboot seals OpenBao, [ADR 0018](../../decisions/0018-secrets-store-unsealing.md)), the guest agent on `network_infra`, then `host_hardening`, then a prune of the Docker images no container uses on `managed_hosts` ([`docker-daemon.md`](docker-daemon.md#pruning-images)). |
| `playbooks/network-infra.yaml` | `inventory/inventory.yaml` | Configures Tailscale on `network_infra`, one host at a time: the `tailscale_node` role, which joins a logged-out node with the key in `TAILSCALE_AUTHKEY`. A check run is `-e network_infra_check=true`. See [`network-infra.md`](../infra/network-infra.md#tailscale-node-configuration). |
| `playbooks/restore.yaml` | `inventory/inventory.yaml` | Restores one app's named volume(s) from a decrypted backup archive. See [`restore.md`](../disaster-recovery/restore.md). |
| `playbooks/restore-discovery-setup.yaml` | `inventory/inventory.yaml` | Controller-only: renders the batch-restore manifest + read-only `rclone.conf` `restore_all.py` uses. See [`restore.md`](../disaster-recovery/restore.md). |
| `playbooks/restore-minecraft-world.yaml` | `inventory/inventory.yaml` | Phase 2 of a minecraft restore: unpacks the newest backup tar into the live world. Needs `-e restore_world_confirm=true`. See [`restore.md`](../disaster-recovery/restore.md). |
| `playbooks/volume-file-rm.yaml` | `inventory/inventory.yaml` | Removes specific, named file(s) from a volume that's staying deployed, without touching the rest of its content. See [`volume-maintenance.md`](volume-maintenance.md). |
| `playbooks/volume-reset.yaml` | `inventory/inventory.yaml` | Wipes a volume entirely and recreates it, restoring only Ansible-seeded content. See [`volume-maintenance.md`](volume-maintenance.md). |
| `playbooks/rotate-secret.yaml` | none — `hosts: localhost` | Writes a fresh value for one generated secret into OpenBao; the next `deploy.yaml` run delivers it. See [`secrets-rotation.md`](../security/secrets-rotation.md). |
| `playbooks/bootstrap-secrets.yaml` | none — `hosts: localhost` | Leading play imported by `deploy.yaml`/`restore.yaml` to resolve `secret_catalog.yaml`. See [`secrets.md`](../security/secrets.md). It reads step-ca's root certificate with a module that has no check mode, so under `--check` the result is skipped and the play fails: no playbook that imports it can be previewed with `--check`. |
| `playbooks/opnsense.yaml` | none — `hosts: localhost` | Applies the OPNsense gateway's configuration through its API (`opnsense_gateway` role). Needs three `-e` variables; see [`tofu/opnsense-vm.md`](../infra/tofu/opnsense-vm.md). |
| `playbooks/pin-telegram-topics.yaml` | none — `hosts: localhost` | Pins a static header message in each Telegram forum topic. See [`telegram-notifications.md`](../monitoring/telegram-notifications.md). |
| `playbooks/ci_boot_test.yaml` | `ci-inventory/` | CI-only: seeds one app for the compose boot-test job. See [`ci/gates.md`](../engineering/ci/gates.md#compose-boot-test). |

Each is listed in [`ansible/tests/playbook_tiers.toml`](../../../ansible/tests/playbook_tiers.toml) with the layer that tests it ([the rule](../testing/ansible-tests.md#playbooks)).

## Roles

| Role | Purpose |
| :--- | :--- |
| `apt` | System package updates. |
| `fwupd` | Firmware updates. |
| `docker` | Docker Engine install, with its apt key checked against a pinned fingerprint ([`apt-signing-keys.md`](apt-signing-keys.md)), and the `daemon.json` defaults. See [`docker-daemon.md`](docker-daemon.md). |
| `host_hardening` | Includes the hardening collection's allow-listed areas; today, unattended security updates. See [`host-hardening.md`](../infra/host-hardening.md). |
| `qemu_guest_agent` | Installs `qemu-guest-agent` for Proxmox VM integration. |
| `tailscale_node` | Installs and joins a Tailscale node and sets the preferences the role owns. See [`network-infra.md`](../infra/network-infra.md). |
| `compose` | Reusable init/deploy/cleanup tasks for one compose app. |
| `compose_app` | Batch-drives `compose` for every non-infra app. |
| `caddy` | Renders Caddyfile, builds custom image, deploys. |
| `caddy_cert_expiry` | Alerts if Caddy's live-serving cert is expiring/unreachable. |
| `bind9` | Renders zone files, deploys, rewires host DNS. |
| `cd_agent` | The CD agent host: one sandboxed unit, timer and user per job, and `sshd` limited to the operator host. See [`cd-agent-host.md`](cd-agent-host.md). |
| `egress_proxy` | An egress proxy of either tier: Squid admitting each consumer of its tier to its own allowlist, rendered from the one source, under a sandboxed unit. See [`egress-proxy.md`](../infra/egress-proxy.md). |
| `operator_host` | The operator host: `sshd` limited to the admin user and the two hardware-backed keys, each requiring the PIN and a touch, and the hardening baseline. See [`operator-host.md`](../infra/operator-host.md). |
| `openbao` | Chowns openbao's data volume to its own non-root user before it first starts, deploys. |
| `openbao_cli` | Installs/verifies a native `bao` CLI on `security`, version-matched to the running server. |
| `opnsense_gateway` | Controller-only: writes the gateway's aliases and zone rules through its API. See [`tofu/opnsense-vm.md`](../infra/tofu/opnsense-vm.md). |
| `seaweedfs_bucket` | Ensures the SeaweedFS backup bucket exists on `storage`. |
| `lldap_bootstrap` | Automates lldap's `observer` account for tinyauth's LDAP bind. |
| `step_ca_client` | Shared prerequisite: caches step-ca's root cert on the host. |
| `step_ca_cert` | Issues/renews a per-app cert from step-ca (lldap's LDAPS cert, OpenBao's TLS listener cert). |
| `telegram_notify` | Shared library role: direct-curl Telegram alert unit. |
| `telegram_topic_pins` | Shared library role: posts/pins a static per-topic header message, control-node-only. |
| `gatus_push` | Shared library role: direct-curl unit that POSTs a job's heartbeat to its Gatus external endpoint with its bearer token. |
| `systemd_reload` | Shared library role: the one `Reload systemd` handler, plus the notifier reload and handler flush the timer roles run before enabling their timers. |
| `tinyauth_ca_trust` | Builds the CA bundle tinyauth needs to trust step-ca-issued certs. |
| `tinyauth` | Molecule-only: deploys tinyauth for real in its own scenario. |
| `backup_agent` | Per-host backup aggregation into SeaweedFS |
| `cloud_sync` | Offsite replication of SeaweedFS archives to R2/B2/OCI. |
| `restore` | Restores a decrypted backup archive back to a named volume. |
| `restore_discovery` | Controller-only: renders the batch-restore manifest + read-only `rclone.conf` for `restore_all.py`. |
| `secrets` | Generates/validates every entry in `secret_catalog.yaml`. |
| `molecule_helpers` | Shared Molecule test fixtures/setup, not deployed. |

## Common commands

All run from `ansible/`. Converge everything:

```bash
ansible-playbook playbooks/deploy.yaml
```

One host (keep `localhost` for the [secrets play](deployment-flow.md#play-0-notes)):

```bash
host=services
ansible-playbook playbooks/deploy.yaml --limit "$host,localhost"
```

Skip the Docker install on hosts that have it:

```bash
ansible-playbook playbooks/deploy.yaml --skip-tags initial-setup
```

On a provisioned host, pull or rebuild changed images and recreate their containers:

```bash
ansible-playbook playbooks/deploy.yaml --tags images
```

Re-render the Caddyfile and DNS zones, restarting only what changed:

```bash
ansible-playbook playbooks/deploy.yaml --tags infra
```

What each tag covers is under [Tags](deployment-flow.md#tags).

## Inventory

`inventory/inventory.yaml` holds the groups and addresses hosts by `<host>.{{ host_domain }}` (DNS name), the same for `managed_hosts` and `network_infra`; `cd_agent` is addressed by its static IP. The playbooks `deploy.yaml` and `maintenance.yaml` run on it once DNS is up.

`ansible.cfg` loads `inventory/inventory.yaml` and then `inventory/tofu-hosts.yaml`, the file `tools/tofu_inventory` generates from the Tofu outputs ([`vm-provisioning.md`](../infra/vm-provisioning.md#tofu--ansible-handoff)). A host named in both takes its `ansible_host` and `ansible_user` from the later file. An explicit `-i` replaces the configured list, so a run that targets a Tofu-provisioned host passes both files, in that order. The generated file is gitignored: without it Ansible warns that it cannot parse the source and carries on.

`inventory/inventory.yaml` also defines groups the roles depend on directly:

- **`app_hosts`** — every host that owns `compose_apps` / `dns_zones` / `caddy_domain`; the `bind9` role iterates this group's `hostvars` to build DNS zone files.
- **`dns`** — the host (`services`) the `bind9` role actually runs on.
- **`cd_agent`** — the CD agent host, in none of `managed_hosts`, `app_hosts` or `patched_hosts`; only `playbooks/cd-agent.yaml` targets it. See [`cd-agent-host.md`](cd-agent-host.md).
- **`egress_proxy`** — the egress proxies, in none of `managed_hosts` or `app_hosts` and in `patched_hosts`; only `playbooks/egress-proxy.yaml` targets them besides maintenance, run from the operator host. Their allowlists are `group_vars/egress_proxy.yaml`. See [`egress-proxy.md`](../infra/egress-proxy.md).
- **`operator_host`** — the operator host, in none of `managed_hosts`, `app_hosts` or `patched_hosts`; only `playbooks/operator-host.yaml` targets it, run on the host itself over a local connection. See [`operator-host.md`](../infra/operator-host.md).
- **`network_infra`** / **`patched_hosts`** — non-app infrastructure hosts and the managed_hosts+network_infra alias `maintenance.yaml` patches. See [`network-infra.md`](../infra/network-infra.md).
