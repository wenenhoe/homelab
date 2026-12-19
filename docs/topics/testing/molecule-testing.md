# Molecule Testing

Each role is tested in isolation with [Molecule](https://ansible.readthedocs.io/projects/molecule/), its scenarios under `ansible/roles/<role>/molecule/<scenario>/`. A scenario starts a real Docker container, converges the role into it, converges again to check idempotence, then verifies the result.

## Running scenarios

Each block starts at the repository root, with the [Python environment](../deploy/controller-setup.md#python-environment) activated. Set the names to the role and scenarios you want.

One scenario of one role:

```sh
role=compose scenario=volumes
(cd "ansible/roles/$role" && molecule test -s "$scenario")
```

Every scenario of one role:

```sh
role=compose
./ansible/scripts/molecule-test-all.sh "$role"
```

Several scenarios of one role (repeat `-s`):

```sh
role=compose
./ansible/scripts/molecule-test-all.sh "$role" -s reset -s build
```

Several scenarios at once, here four of them:

```sh
role=compose
./ansible/scripts/molecule-test-all.sh -j 4 "$role"
```

Every scenario of every role:

```sh
./ansible/scripts/molecule-test-all.sh
```

`molecule-test-all.sh` runs one `molecule test -s <scenario>` at a time from each role's directory, in name order, and stops a role at its first failure. With `-j N` it runs N at once, across roles too, on the one Docker daemon: every scenario's dependencies are installed first, one at a time, each scenario's output is printed whole when it ends, and a failure starts no further scenario of that role. A scenario that runs past `MOLECULE_SCENARIO_TIMEOUT` seconds (900 unless set) is stopped, torn down with `molecule destroy` and counted as failed, with the time-out in its output, since the output of a scenario is held until it ends and a hung one would leave nothing in a job that was cancelled; a cancelled run prints what every scenario still running had written. A CI leg runs with `-j 4`, as many as a runner has cores ([ADR 0124 (Molecule leg core use)](../../decisions/0124-molecule-leg-core-use.md)). A throwaway helper a scenario starts on the control node's daemon (the `secrets` scenarios') is named from its role and scenario (`step-ca-<role>-<scenario>`, `openbao-<role>-<scenario>`, with host directories, a network and a published port of its own; [`vars/helper_names.yml`](../../../ansible/roles/molecule_helpers/vars/helper_names.yml) derives the names, and the helpers take them as variables), and [`test_molecule_helper_names.py`](../../../ansible/tests/test_molecule_helper_names.py) fails when two such scenarios resolve to one container, network, host directory or port. Every other scenario starts its helpers inside its own Docker-in-Docker platform, on a daemon of its own, so the fixed names (`step-ca-test`, `openbao-test`, `lldap-test`, `seaweedfs-test`, `caddy-proxy`) cannot collide, and `-j` is safe for every role. A scenario that starts a helper on the control node passes its own names and ports, or the check fails. `molecule test --all` from `ansible/` does not work: Molecule's scenario glob does not reach `roles/*/molecule/*/`, and a recursive glob rejects the many scenarios named `default` as duplicates.

The script prints a table of seconds per scenario, which CI also puts in the job summary and which shows whether a role is worth splitting across runners. With `MOLECULE_TIMINGS_FILE` set it writes the same rows, tab-separated, to that file for [the scheduled timing run](molecule-timings.md), and refuses `-j`, since times taken side by side are not comparable. `MOLECULE_WALL_FILE`, for a run of exactly one role, writes one row for the whole run instead, which is how long a pull request's leg takes at `-j`.

## Scenario matrix

One line per scenario. What exactly each one asserts is in its `verify.yml` and, for refusals, its `converge.yml`.

| Role | Scenario(s) | What it covers |
| :--- | :--- | :--- |
| `apt` | `default` | Package updates, with no systemd or privileged mode. |
| `fwupd` | *(none)* | Needs real firmware and LVFS hardware. |
| `docker` | `default` | Engine install; `no-new-privileges` and log rotation defaults reach a new container; a `daemon.json` key the role does not own survives. |
| | `prune` | An image no container references is removed and one a stopped container uses stays; a second run removes nothing. Only a prune that reaches tagged images passes. |
| `host_hardening` | `default` | Unattended security updates read back from the effective apt configuration. |
| | `not_debian` | A host that is not Debian-based: the first guard fails before any area is included. |
| `cd_agent` | `default` | Fixture jobs run for real as their own users: what ran, job isolation, successor chains, timers, installed tools and the `sshd` restriction. |
| | `invalid_input` | The role hands its checks its own values: a bad address, admin user, job entry, job list and chain are each refused by the check that names it, and so is the controller's own machine, before the host is touched. The shapes themselves are tested in [`test_cd_agent_inputs.py`](../../../ansible/tests/test_cd_agent_inputs.py). |
| `egress_proxy` | `default` | A real Squid under systemd: a consumer's tunnel and plain request to its own names pass, and a name no one lists, a neighbour's, the other tier's and an address that is no consumer are each refused with a 403 beside those controls. The other tier's consumer, address and names are in no directive, the last rule denies all, Squid listens on its own address only, and its unit's sandbox and the unprivileged worker are read back. The shapes of the source are tested in [`test_egress_allowlists.py`](../../../ansible/tests/test_egress_allowlists.py). |
| | `invalid_input` | The role hands its check its own values: an unknown tier, a privileged port, a wildcard listen address, a consumer that is a whole network, a consumer with no allowlist and a name that would start a directive are each refused by the check, before the host is touched. The shapes themselves are tested in [`test_egress_allowlists.py`](../../../ansible/tests/test_egress_allowlists.py). |
| `operator_host` | `default` | The admin user's key file and the effective `sshd` configuration: only that user, `publickey` alone, `sk-ssh-ed25519@openssh.com` as the one key type, and the baseline's unattended updates. |
| | `invalid_input` | A single key, a repeated key, a key that is not hardware-backed or carries options, root or a bad user name, a wildcard address, and a machine that does not hold the host's address are each refused by the check that names them. |
| `qemu_guest_agent` | `default` | Package install, and the shipped unit still has the udev-activated shape ([`qemu-guest-agent.md`](../infra/qemu-guest-agent.md)). |
| `tailscale_node` | `default` | A logged-out node joins with a key and tag; the vendor apt source is replaced, forwarding is on and the key is left in no file. |
| | `client_node` | A node that advertises nothing: the earlier forwarding drop-in is removed and only DNS and auto-update are set. |
| | `drift` | A check run reports a hand change and applies nothing, and the next run repairs it. Starts with the daemon down. |
| | `no_key` | A logged-out node with no key is refused before anything is installed. |
| `compose` | `default` | Init and deploy happy path. |
| | `volumes` | Named-volume creation, config seeding with owner and mode kept, teardown. |
| | `scripts` | Both script deployment paths: direct copy and volume-seeded. |
| | `mounted_files` | A changed read-only mounted config and script recreate the service that mounts them and no other, also on the run after one that failed before deploying; a second run changes nothing; an app with no such mount has no override file. |
| | `real_step_ca` | The real step-ca stack: healthy on a fresh deploy with the entrypoint mounted read-only from the stack directory, and healthy again after a restart that counts no restart. |
| | `beszel_agent_rules` | The proxy image started on `beszel-agent`'s rules file (`docker/beszel-agent/configs/`) in front of a fake Docker socket: each call the pinned agent makes arrives, and each other call, a write verb on any path and a container id that is not 12 to 64 hexadecimal digits is stopped, call by call. The pinned agent image run against that proxy lists the fake's container and reads its stats, shown by 200s in the proxy's request log. |
| | `real_seaweedfs` | The real SeaweedFS stack: the identity file is mounted read-only from the stack directory at mode `0600` and owned by the image's `seaweed` user and group, only that user reads it, and the server, running as that user, enforces the identities in it, also after a restart. |
| | `seed_recovery` | A seed that fails after staging and a seed with no restart after it are each finished by the next run, which seeds and restarts what is owed and leaves what the app wrote; a run with nothing to do seeds and restarts nothing. |
| | `seed_records` | A volume with no record is taken as it is when it matches the staged content and seeded when it does not; a volume created again, also at once after the old one, is seeded. |
| | `seed_reset_tags` | `reset_volume.yaml` leaves nothing owed; `--tags images` leaves a pending restart and `--tags infra` carries it out. |
| | `restart_after` | The apps an app lists in `restart_after` are restarted after it is recreated or restarted onto seeded content, also on the run after one whose restart of them failed; a run that did neither restarts nothing. |
| | `build` | The `build: true` deploy branch. |
| | `orphan_service` | A service removed from a stack's compose file has its container removed by the next deploy, and the service that stays keeps running; a second run changes nothing. |
| | `cleanup` | `cleanup_orphans.yaml` choosing orphans, honouring the exclusion list and stopping on an unreadable daemon; `cleanup.yaml` dry run, keep-content path and label-fallback teardown. |
| | `reset` | A reset restores seeded config, discards runtime state, and refuses without confirmation; `volume_reset` refuses an app or volume the host does not declare; `volume_file_rm` removes only the named files with the stack stopped or left running and refuses each bad input without creating a volume. |
| `compose_app` | `default` | Batch run of `compose/` across apps. |
| | `strict` | `compose_app_continue_on_error: false`. |
| | `continue_on_error` | One broken app is reported while the healthy ones still deploy. |
| `secrets` | `default` | Generates `hex` and `uuid4` entries once and reads `manual` ones; formats and `0600` modes. |
| | `manual_missing` | A `manual` entry with no cache file fails, naming the secret. |
| | `vault_approle_missing` | Blank AppRole credential files fail before OpenBao is contacted. |
| | `vault_approle_files_missing` | Absent AppRole credential files fail through their own check. |
| | `cache_dir_env` | `HOMELAB_SECRETS_DIR` chooses the cache directory, and a relative value is refused. |
| | `delivered_root_cert` | A delivered root certificate that differs from the fetched one fails, naming the file. |
| | `vault_manual_missing` | A real AppRole login, then a failure for a `manual` secret never written to OpenBao. |
| | `vault_backed` | Against real OpenBao: create then reuse, checked by KV version; concurrent creators; no value in `-vvv` output; no `delete` on `hosts/*`. |
| | `rotate_secret` | Runs the real `rotate-secret.yaml`: each value changes and its KV version rises by exactly one. |
| | `snapshot_restore` | The [restore drill](../security/openbao/backup-restore.md) on a second node. Runs on every bump of the OpenBao pin. |
| `caddy` | `default` | Custom Caddy build and deploy, with the Caddyfile mounted read-only from the stack directory; a `read_only: true` route proxies reads and answers writes with 405. |
| | `served_file` | A Caddyfile Caddy rejects is staged and never served, on that run or the next, and the running Caddy keeps the previous one; a valid change is served and recreates Caddy onto it; a run with nothing to change recreates nothing; a compose file that names no image stops the run at the validation and leaves both alone. |
| | `unregistered` | Without the Compose app, config renders and the image builds but nothing is served or deployed. |
| `caddy_cert_expiry` | `default` | The check script against a live TLS handshake, the Gatus push config, and the `OnFailure=` alert for an unknown name. |
| | `no_routed_apps` | A host with no `caddy:` route fails, naming what is missing. |
| `telegram_notify` | *(none)* | Library role, covered through the roles that include it. |
| `opnsense_gateway` | *(none)* | Needs a gateway API. `ansible/tests/test_opnsense_pin.py` and `test_opnsense_policy.py` check the collection pin and zones. |
| `telegram_topic_pins` | *(none)* | Runs only on the control node (`pin-telegram-topics.yaml`). |
| `gatus_push` | *(none)* | Library role, covered through the roles that include it. |
| `systemd_reload` | *(none)* | Library role, covered through the roles that include it. |
| `bind9` | `default` | Zone rendering and reload with no secondary: transfers refused, no key rendered. A zone change whose seed fails is seeded and restarted onto by the next run. A run with nothing to change is the idempotence run, and `compose`'s `seed_recovery` covers one after a recovery. |
| | `secondary` | Primary and secondary: keyed transfers only, matching serials, and a new record arrives without a restart. |
| | `invalid_host_records` | The role hands its checks its own values: a bad name, a name held twice and a missing host zone are each refused by the check that names it, and a valid host passes. Every case is tested in [`test_bind9_host_records.py`](../../../ansible/tests/test_bind9_host_records.py). |
| `seaweedfs_bucket` | `default` | Creates a missing bucket with versioning and a compliance default retention of the window `backup_defaults` sets; a plain delete leaves the version stored behind a delete marker. |
| | `converted_bucket` | A bucket made before the lock and converted by the runbook's two S3 calls is accepted as it is: the role changes nothing, the archive written before the conversion has no lock, the next one has it, and a delete of the locked version by its id is refused for the admin identity. |
| | `unlocked_bucket` | A bucket that exists without Object Lock makes the role fail on the module's refusal at the first attempt, with the bucket still unlocked. |
| | `cold_start` | A gateway whose S3 port refuses connections for the first seconds is retried until it answers, and the bucket is then created. |
| | `server_error` | A gateway that answers every request with 503 is retried until the attempts run out. |
| | `wrong_credentials` | Bad credentials fail at once instead of being retried. |
| | `identity_scoping` | The production `s3-identity.json.j2`, with the bucket made by the role: each host reaches only its own prefix, the cloud-sync reader cannot write, and a delete of a fresh archive by its version id is refused for the writing host and for the admin identity. |
| | `lifecycle_jobs` | The real SeaweedFS stack: the worker registers the `s3_lifecycle` and `vacuum` jobs only, a container on `caddy-proxy` is refused on all four of the admin's ports and no route points at them, and after the server restarts in place the admin and worker restart themselves and the worker registers again. The role's rule is stored with its three actions and the second run changes nothing; a count-based rule stands in for the day count, and one run of the job on demand removes the expired superseded versions and a `.sig`'s, leaves a locked archive's versions and removes a delete marker with nothing behind it. |
| | `signals` | The two checks run through their own units against a real S3 target: each sends its heartbeat while its condition holds, withholds it when a noncurrent version is older than the limit or the filesystem has less free than the minimum, and sends it again once the condition is gone. |
| `step_ca_client` | `default` | The cached root certificate matches the CA's byte for byte. |
| | `not_running` | No step-ca: the first guard fails. |
| `step_ca_cert` | `default` | First certificate for lldap on an empty volume, recovery from its crash loop, and the renewal unit's commands and effects. |
| | `renewal_timing` | The timer skips a certificate that is not due and renews one that is. |
| | `signal_chown` | OpenBao: ownership returns to `openbao` and the listener serves the renewed certificate without a restart; the container mounts its `openbao.hcl` read-only from the stack directory, refuses a write to it, and reads a changed one after the deploy. |
| | `not_running` | No target container: fails before anything touches step-ca. |
| | `san_drift` | A certificate for other names fails with the reissue command and is left unchanged. |
| | `probe_fails` | A probe that cannot run stops the role instead of issuing over a certificate. |
| | `renew_restarts_after` | The renewal unit's own line restarts each app listed in `step_ca_cert_renew_restarts_after`, each its own compose project, and leaves the renewed app alone. |
| | `issue_fails` | An unreachable CA fails the issuance, naming the lookup that failed, and the scratch provisioner password file is removed. |
| `lldap_bootstrap` | `default` | Creates the observer account in `lldap_strict_readonly`, repairs a deleted one, and stops at a refused password, at the final assertion when `bootstrap.sh` exits 0 on an account that does not bind or is not in the group, and at the bootstrap task on a network lldap is not on or an admin password it refuses. |
| | `not_running` | No lldap: the guard fails before anything else. |
| `openbao` | `data_chown` | The data volume chown reaches the whole subtree with modes kept, and is skipped when the top directory already matches. |
| `openbao_cli` | `default` | Pinned `.deb` install, version matching the server, TLS `bao status`, and the server unit masked. |
| | `not_running` | No `openbao` container: fails before downloading anything. |
| `tinyauth` | `default` | Real tinyauth binds to a throwaway lldap and reports healthy, on a `/data` volume owned by the unprivileged account that seeds it in production, with `tinyauth.db` created there; a restart leaves it healthy with no restart counted. |
| | `missing_app` | A host whose apps do not include `tinyauth`: the role's first guard names the apps it was given. |
| `tinyauth_ca_trust` | `default` | tinyauth with `tinyauth_ldap_insecure: false` trusts lldap's step-ca certificate ([`lldap.md`](../services/lldap.md)). A bundle written by a run whose deploy failed is deployed by the next run, which recreates tinyauth onto it, and a run after that recreates nothing. A stopped tinyauth, and a system bundle or root certificate that cannot be read, stop the run at the guard or the read. |
| | `not_running` | No tinyauth: the guard fails before any CA bundle work. |
| `backup_agent` | `default` | The stack deployed through the `compose` role from `docker/backup-agent/` (symlinked) and the catalog's own entry, with the `compose` role's label on the proxy and the agent. Per-app schedules and stop labels, encrypted archives that decrypt, least-capability volume reads, stale-schedule removal and the freshness push. The agent and the signing unit write with the production identity file rendered for the host, scoped to its own prefix, so an upload that needs bucket rights fails here as it does there; the signing unit's work directory is not on a tmpfs, and the unit exits nonzero when a step fails. |
| | `no_stop_apps` | With no app to stop, no Docker API proxy is rendered, though the rules file is still deployed; a changed schedule recreates the agent. |
| | `varying_cron` | Different cron cadences give different freshness thresholds, from the longest gap. |
| | `docker_api_rules` | The proxy image started on the stack's rules file (`docker/backup-agent/configs/`) in front of a fake Docker socket: each allowed call arrives and each refused call is stopped, call by call. |
| `cloud_sync` | `default` | Syncs each host's apps to their cloud targets; the job's real side effects, and repair of hand-edited units. |
| `restore` | `default` | Stop, extract, overwrite, redeploy, with the archive's owners and modes. |
| | `multi_volume` | Several volumes from one archive, ignoring a decoy and another app, each keeping the archive's owner. A scratch volume an earlier attempt left is reset before extracting, and a refused run removes it. |
| | `uncompressed_archive` | The same restore from a plain `.tar`. |
| | `validation_failure` | A missing or unreadable archive blocks every destructive step. |
| | `confirmation_declined` | `restore_confirm: false` blocks every destructive step. |
| `restore_discovery` | `default` | Manifest and `rclone.conf` content and order, the region line of a target that sets one, and the modes of the output directory and both files, from the production entries of `caddy`, `lldap` and `step-ca` and synthetic placeholder apps. |
| | `app_collision` | One app name backed up on two managed hosts: the guard names the app and both hosts. |
| | `nothing_discovered` | No app on any managed host has backup volumes: the guard fails before the manifest is built. |
| | `discovery_and_restore` | `restore_all.py` picks the newest signed object, skips a newer unsigned one, refuses an archive another host's key signed under a host's prefix, and falls over to a cloud target, with real S3, GPG and `ssh-keygen`. |

## Scenarios on the control node

A scenario whose result reads only the Docker daemon, the role's own variables or the controller's files has no platform, runs on the control node (`driver: default` with `managed: false`, `ansible_connection: local`) and takes seconds where a platform takes up to a minute. When to choose this shape and the rules it holds (check mode, `/tmp`, the shared prepare, a `destroy` before it) are in [`ansible-tests.md`](ansible-tests.md#scenarios-on-the-control-node). This table is every such scenario and each place it departs from those rules.

| Scenario | Check mode | Why, and what it does instead |
| :--- | :--- | :--- |
| The five `not_running` | Yes | Each names a container no daemon holds. |
| `tinyauth/missing_app` | Yes | The role's first guard is an `assert` over `resolved_apps`, which a check run runs. |
| `host_hardening/not_debian` | Yes | The guard is an `assert` over facts the converge sets itself, which a check run runs. |
| `restore_discovery/{app_collision, nothing_discovered}` | Yes | Each guard is an `assert` over hosts the converge registers, which a check run runs. |
| `cd_agent/invalid_input` | Yes | It is the machine the role must refuse. |
| `egress_proxy/invalid_input` | Yes | Every case is refused by the role's first task, an `assert`, which a check run runs. |
| `operator_host/invalid_input` | Yes | It is the machine the role must refuse, since it does not hold the operator host's address. |
| `caddy_cert_expiry/no_routed_apps` | Yes | Resolves its apps through the helper without creating the stacks directory. |
| `bind9/invalid_host_records` | Yes | Every task is an `assert`, which a check run does run. |
| `backup_agent/varying_cron` | Yes | Its tasks are `set_fact` and `assert`, which a check run does run. Its assertions on the freshness thresholds are in `converge.yml`, so it has no `verify.yml`, and it is not a refusal, so it keeps its idempotence step. |
| `compose/beszel_agent_rules` | No | It starts the proxy and the agent image on the controller's Docker daemon and a fake socket process, which a check run would skip. What it writes stays under `/tmp/beszel-agent-rules` and in its `cleanup.yml`. Starting and removing the containers reports changes every run, so it has no idempotence step. It runs the checker of `backup_agent/docker_api_rules` from that role's directory. |
| `backup_agent/docker_api_rules` | No | It starts the proxy image on the controller's Docker daemon and a fake socket process, which a check run would skip. What it writes stays under `/tmp/backup-agent-api-rules` and in its `cleanup.yml`. Starting and removing the container reports changes every run, so it has no idempotence step. |
| `tailscale_node/no_key` | Yes | Runs the stub client from the checkout with its state under `/tmp`, so it has a `prepare` of its own that stages the stub and resets the coverage data. |
| `restore/validation_failure`, `restore/confirmation_declined` | No | The role's archive probe is a `command`, which a check run skips. Each points `compose_deploy_dir` at a directory that does not exist, so a guard that stopped working fails at the stop task, which the scenario's failed-task assertion does not accept. What each writes stays under `/tmp` and in its `cleanup.yml`. They keep their idempotence step. |
| Seven `secrets` scenarios (`default`, `manual_missing`, `vault_approle_missing`, `vault_approle_files_missing`, `cache_dir_env`, `delivered_root_cert`, `vault_manual_missing`) | No | They assert the files the role leaves, so they cannot be check runs. Every task is `delegate_to: localhost`; what they write stays under `/tmp` and in their `cleanup.yml`. `default` keeps its idempotence step. |
| `restore_discovery/default` | No | It asserts the manifest and `rclone.conf` the role renders, so it cannot be a check run. Every task is `delegate_to: localhost`; what it writes stays under `/tmp/restore-discovery-default` and in its `cleanup.yml`. It keeps its idempotence step. |
| `secrets/vault_backed`, `secrets/rotate_secret`, `secrets/snapshot_restore` | No | They assert what the role leaves in OpenBao and under `/tmp`, and run `docker` commands, so they cannot be check runs. Every task is `delegate_to: localhost`; the OpenBao and step-ca helpers they start run on the control node's own daemon under names derived from the scenario, and what they write stays under `/tmp/secrets-molecule-<scenario>` and in their `cleanup.yml`. `vault_backed` keeps its idempotence step; the other two change something every run and have none. |

`openbao_cli`'s `not_running` cannot take another container name, so it fails to refuse on a machine whose daemon runs a container named `openbao`.

Beyond Docker, `cd_agent`'s and `openbao_cli`'s `default` need network access to GitHub, and `backup_agent`'s `default` needs `gpg` on the controller. `backup_agent`'s `docker_api_rules` and `compose`'s `beszel_agent_rules` reach the proxy container by its bridge address, so the controller's Docker daemon must run on the same host.

The scaffolding the scenarios share, in `molecule_helpers`, and how its Docker-in-Docker containers work are in [`molecule-fixtures.md`](molecule-fixtures.md).

## Idempotence exceptions

These scenarios have no `idempotence` step:

| Why | Scenarios |
| :--- | :--- |
| Every run is a refusal the scenario expects | `bind9/invalid_host_records`, `cd_agent/invalid_input`, `egress_proxy/invalid_input`, `operator_host/invalid_input`, `tailscale_node/no_key`, `caddy_cert_expiry/no_routed_apps`, `secrets/{manual_missing, vault_manual_missing, vault_approle_missing, vault_approle_files_missing, cache_dir_env, delivered_root_cert}`, `{step_ca_client, step_ca_cert, lldap_bootstrap, openbao_cli, tinyauth_ca_trust}/not_running`, `step_ca_cert/issue_fails`, `tinyauth/missing_app`, `host_hardening/not_debian`, `restore_discovery/{app_collision, nothing_discovered}`, `seaweedfs_bucket/server_error` |
| What it runs is meant to change something every time | `restore/{default, multi_volume, uncompressed_archive}`, `secrets/{rotate_secret, snapshot_restore}` |
| It waits out a real certificate lifetime | `step_ca_cert/renewal_timing` |
| Its check run reports a difference every time | `tailscale_node/drift` |
| It starts and removes a container each run | `backup_agent/docker_api_rules`, `compose/beszel_agent_rules` |

[The doc-drift check](../documentation/doc-checks.md#indexes-and-reference-tables) holds this table to the scenarios whose `test_sequence` leaves the step out, so a scenario cannot lose it, and a row cannot outlive it, unnoticed.

One more is narrower than it looks:

- `cloud_sync`'s step covers only rendering. A oneshot sync reports changed each time it fires, so `verify.yml` triggers it separately; `side_effect.yml` then edits the notifier and push units by hand and checks that a converge puts them back.

## What a pass does not show

| Scenario | Limit |
| :--- | :--- |
| `tailscale_node` | The client is a stub answering from a state file, since a join needs a control plane. Its preference keys and values are those recorded in [`network-infra.md`](../infra/network-infra.md); real `tailscaled` runs but nothing talks to it. |
| `cloud_sync` | SeaweedFS stands in for R2, B2 and OCI, whose credentials CI does not have. |
| `caddy_cert_expiry` | The internal CA's certificates are too short-lived for the production threshold, so the live pass uses `caddy_cert_expiry_threshold_days: 0`. |
| `seaweedfs_bucket/cold_start`, `seaweedfs_bucket/server_error` | The port that refuses connections is closed by a firewall rule, and the 503s come from a stub: the retry condition is shown, not what SeaweedFS or Caddy send while starting or overloaded. |
| `step_ca_cert/default` | Runs the renewal commands directly; only `renewal_timing` exercises the timer's `needs-renewal` gate. |
| `host_hardening`, `qemu_guest_agent` | Service tasks do not run in these containers. |

## Writing assertions

What a scenario asserts, how a negative path is checked and how a scenario is kept short are in [`ansible-tests.md`](ansible-tests.md#scenarios-on-a-platform).

## Adding a new scenario

1. Copy an existing scenario directory, such as `compose/molecule/default` for anything deployed with Compose.
2. A scenario that [needs no platform](ansible-tests.md#scenarios-on-the-control-node) copies one of [the control-node scenarios](#scenarios-on-the-control-node), whose `molecule.yml` names `localhost` and has no `create`. Otherwise, for Docker-in-Docker, use `ghcr.io/wenenhoe/molecule-dind:general@sha256:…` as the platform `image:`, with the digest from an existing scenario, and point `prepare` at `molecule_helpers/playbooks/prepare_dind_prebuilt.yml`. A scenario with nothing to prepare points `prepare` at `molecule_helpers/playbooks/reset_coverage.yml` and has no `prepare.yml` of its own, since a copy of it would only reset the coverage data. Docker is running once the container boots, so `converge.yml` does not install it. The exceptions are `docker` (it tests the install) and `bind9` ([why](molecule-fixtures.md#pre-baked-dind-image)).
3. If the role uses `app_catalog` or `compose_apps`, point `converge.yml` at `molecule_helpers`' `resolve_compose_apps.yaml` and read `resolved_apps`. Then, as the role needs:

   | The role reads | In the scenario |
   | :--- | :--- |
   | its own host's `backup_plan` | define `backup_defaults`, and run `resolve_backup_plan.yaml` after `resolve_compose_apps.yaml` |
   | other hosts' `resolved_apps` (hosts built with `add_host`) | set each one with `\| resolve_apps(app_catalog)` |
   | other hosts' `backup_plan` | define `backup_defaults`, and give each `add_host` host `backup_plan: "{{ ... \| resolve_apps(app_catalog) \| backup_plan(backup_defaults) }}"` |
   | `backup_hosts`, itself or through the SeaweedFS identity file | after the `add_host`, `set_fact` it from `groups['<group>'] \| backup_hosts(hostvars)`; each such host needs a non-empty `backup_plan` |

4. Every container the scenario starts besides its platform, by a fixture, a `docker_container` task or a `docker run` command, sets `cap_drop: [ALL]` and `no-new-privileges:true` ([why, and what is exempt](molecule-fixtures.md#containers-a-scenario-starts)); a test fails otherwise.
5. Add no `dependency.options` or `provisioner.env` block: the base config supplies both.
6. Add the scenario's row to the [matrix](#scenario-matrix), to [Idempotence exceptions](#idempotence-exceptions) if it has no such step, and to [the control-node table](#scenarios-on-the-control-node) if it has no platform.
7. Run every scenario of the role locally before opening a pull request, so [its coverage floor](#coverage) is checked too. CI also runs every role whose watch set the pull request touches ([`ci/change-scoping.md`](../engineering/ci/change-scoping.md#change-scoped-not-a-full-sweep)).

## Coverage

CI holds each tested role to a floor of task coverage, so a new task, loop or `when:` needs a scenario that runs it ([`ci/gates.md`](../engineering/ci/gates.md#molecule-coverage-gate)). `molecule-test-all.sh` without `-s` applies the same floor to each role whose scenarios all passed, from that run's data, and fails on a role under it. With `-s` it says that coverage was not checked. [`molecule-coverage/README.md`](../../../ansible/molecule-coverage/README.md) describes the report.

## What molecule scenarios can't catch: tag wiring

Every `converge.yml` calls its role directly (`include_role: name:
bind9`), never through `deploy.yaml`, so the `images`/`infra` tag scheme
(see [`deployment-flow.md`](../deploy/deployment-flow.md#tags)) is invisible to
these scenarios — nothing here exercises `deploy.yaml`'s own `Include
<role>` wrapper tasks that `--tags images` actually depends on. A
refactor that renames a task or swaps `include_role` for `import_role` in
that chain could break `--tags images`/`--tags infra` silently. Verify
manually before trusting a change to it:

```sh
# paste alone, from ansible/; it waits for the host to try
read -r -p 'host: ' host && ansible-playbook playbooks/deploy.yaml --tags images --limit "$host,localhost" -vvv | grep "TASK \["
```

and confirm only the expected tasks show up.

`compose`'s `seed_recovery` and `seed_reset_tags` are the exception for the tags a Compose-based role reaches: their `verify.yml` runs `tags_play.yml` with `ansible-playbook --tags`, which asserts what `images` and `infra` leave pending and carry out.
