# Fire Drill: Proving the Restore Path Actually Works

For the backup design this proves — encryption, what's covered — see
[`backup.md`](backup.md), and [`backup-threat-model.md`](backup-threat-model.md) for the threat
model it's built against. For the
per-app and batch restore runbooks themselves, see
[`restore.md`](restore.md).

Two levels of "does this actually work," proving different things:

| Level | What it proves | Touches production |
| :--- | :--- | :--- |
| Molecule scenarios | Discovery, selection and decrypt logic against genuine S3 responses and a throwaway GPG key | No |
| Real fire drill | The whole path: a real backup, the real offline GPG key, a scratch host | Reads the real backup; restores only into the scratch host |

## Automated scenarios

`ansible/roles/restore_discovery/molecule/{default,discovery_and_restore}`
run in CI/dev like any other Molecule scenario, held to the task-coverage
floors in `ansible/molecule-coverage/thresholds.yaml`. `default` renders
the manifest/rclone.conf against synthetic fixtures and asserts on
their content (scope derivation, step-ca ordering, cloud-target
fan-out). `discovery_and_restore` runs the real role against a real
throwaway SeaweedFS target and a real freshly-generated GPG keypair,
proving `restore_all.py`'s own discovery logic — newest-signed-object-by-
timestamp selection, the skipping of a newer unsigned archive, the refusal of
an archive another host's key signed under a host's prefix, and falling over to
a cloud target when SeaweedFS is unreachable — against genuine S3 responses, a
genuine signature check and a genuine decrypt, not mocked. Neither touches a real app host or the
real offline private key.

## Real fire drill

This is the only thing that proves the *whole* path end to end: a real
backup, the real offline GPG key, and a scratch/test host, run by hand. **Don't run `restore_all.py`'s full
orchestration for this** — its manifest always resolves each app's
*real* host straight from `app_catalog`/`host_vars`, so it has no
way to target a scratch host instead, and `restore.yaml` is
destructive by design (stops the app, unconditionally overwrites the
live volume, no dry-run). Pointed at real inventory, a drill would be
a real, irreversible production restore. Split it into a read-only
half and a contained half instead:

1. Render the real manifest/rclone.conf (read-only, `hosts:
   controller` only — can't reach a real app host at all):
   ```sh
   cd ansible
   ansible-playbook playbooks/bootstrap-secrets.yaml \
     playbooks/restore-discovery-setup.yaml \
     -i inventory/inventory.yaml --limit localhost
   ```
2. Discover, verify and decrypt one real app's latest signed backup directly — still
   read-only (list, download, `ssh-keygen -Y verify` and `gpg --decrypt` only), still
   nothing remote. The host's key has to be pinned in `allowed_signers` first, or this
   refuses ([signature check](restore.md#signature-check)).
   Pick a simple app for a first drill (`wastebin`: single volume,
   not stopped during backup). Run it from the repo root, since the
   step before leaves the shell in `ansible/`:
   ```sh
   python3 -c "
   import sys; sys.path.insert(0, 'ansible/scripts')
   import restore_all
   bucket, entries = restore_all.load_manifest()
   entry = next(e for e in entries if e.app == 'wastebin')
   result = restore_all.discover_and_decrypt(entry, bucket)
   print(result.source, result.object_name, result.backup_timestamp)
   print('decrypted at:', result.decrypted_path)
   "
   ```
3. Stand up a scratch host where nothing depends on it, such as VLAN 50
   (`192.168.50.0/24`), the isolated block in
   [`vm-provisioning.md`](../infra/vm-provisioning.md). It sits behind its
   own gateway, so reach its SSH port through a port forward on that
   gateway's WAN address, limited to the controller's address.

   Give it a throwaway name in its own inventory file next to
   `inventory/inventory.yaml` (`group_vars/all` loads from that directory),
   never the real one, so no `--limit` typo can reach a real host. Keep it
   uncommitted through `.git/info/exclude`.

   ```yaml
   ---
   all:
     vars:
       ansible_python_interpreter: /usr/bin/python3.14
       ansible_ssh_private_key_file: ~/.ssh/proxmox_vm_servers
       ansible_become_exe: /usr/bin/sudo.ws
     children:
       managed_hosts:
         hosts:
           scratch-wastebin:
             ansible_host: <gateway WAN address>
             ansible_port: <forwarded port>
             ansible_user: <admin account>
             compose_apps:
               - name: wastebin
                 backup:
                   volumes: []
       reference_hosts:
         hosts:
           security:
             ansible_host: "security.{{ host_domain }}"
             ansible_user: secadmin
       controller:
         hosts:
           localhost:
             ansible_connection: local
             ansible_python_interpreter: "{{ ansible_playbook_python }}"
   ```

   - `backup: {volumes: []}` leaves the host with no backup plan, so no
     backup agent is deployed and no S3 credential is needed for a host
     the secret catalog does not know.
   - `security` is outside `managed_hosts` because the secrets play reads
     step-ca's root cert from it. Only `--limit` keeps the plays that
     target `security` off the real host, so list what each play will
     touch first with `--list-hosts`.
   - Every managed host runs the Caddy roles, which render a Caddyfile
     and install a certificate-expiry alert. The scratch host runs no
     Caddy, so `--skip-tags infra` leaves both out. Wastebin joins the
     external `caddy-proxy` network that Caddy's stack creates, so create
     it by hand once Docker is installed. Run the last deploy without `--tags`:
     the tasks that create an app's directory are untagged, and
     `--tags images` skips them.

   ```sh
   cd ansible
   ansible-playbook playbooks/deploy.yaml -i inventory/scratch-firedrill.yaml \
     --limit scratch-wastebin,localhost --list-hosts
   ansible-playbook playbooks/deploy.yaml -i inventory/scratch-firedrill.yaml \
     --limit scratch-wastebin,localhost --tags initial-setup,always --skip-tags infra
   ansible scratch-wastebin -i inventory/scratch-firedrill.yaml -b -m ansible.builtin.shell \
     -a 'docker network inspect caddy-proxy >/dev/null 2>&1 || docker network create caddy-proxy'
   ansible-playbook playbooks/deploy.yaml -i inventory/scratch-firedrill.yaml \
     --limit scratch-wastebin,localhost --skip-tags infra
   ```
4. Restore into it with the already-tested per-app `restore.yaml` —
   against the scratch inventory, with the real archive from step 2:
   ```sh
   # paste alone; it waits for the decrypted_path step 2 printed
   read -r -p 'decrypted_path: ' archive
   ```

   ```sh
   # from ansible/
   ansible-playbook playbooks/bootstrap-secrets.yaml playbooks/restore.yaml \
     -i inventory/scratch-firedrill.yaml --limit scratch-wastebin,localhost \
     -e "{\"restore_app\": \"wastebin\", \"restore_archive_local_path\": \"$archive\", \"restore_volumes\": [\"wastebin_data\"]}"
   ```
   One JSON-object `-e` argument, not separate `-e key=value` pairs —
   see [`restore.md`](restore.md) for why that distinction actually
   matters here, not just style.
   Leave `restore_confirm` unset — read the real `pause` prompt's
   "About to STOP wastebin on scratch-wastebin...", with
   `wastebin_data` named once, before typing `yes`,
   as a last check that `-i`/`--limit` actually did what you expect.
5. Confirm the app boots clean against the restored data, not just that Ansible
   reported success. The restored `state.db` must match the archive's in SHA-256
   and modification time, since a fresh database can have the same size. On the
   controller, with `$archive` from step 4:

   ```sh
   TZ=UTC tar --full-time -tvzf "$archive" --wildcards '*/wastebin_data/state.db'
   tar -xzOf "$archive" --wildcards '*/wastebin_data/state.db' | sha256sum
   ```

   On the scratch host:

   ```sh
   db="$(sudo docker volume inspect -f '{{.Mountpoint}}' wastebin_data)/state.db"
   sudo env TZ=UTC stat -c %y "$db" && sudo sha256sum "$db"
   ```

   Then tear down: delete the gateway's forward and its pass rule, destroy the
   scratch host, and on the controller clear the decrypted plaintext and the
   host's key:

   ```sh
   # paste alone; it waits for the known_hosts name: [address]:port for a forwarded port
   read -r -p 'known_hosts entry: ' entry
   ```

   ```sh
   # from ansible/
   rm -rf files/restore/scratch/
   ssh-keygen -R "$entry"
   ```
6. Record the result in the private drill record, dated, and delete the scratch inventory
   file.

The drill proves that a real backup decrypts with the real key and that the
`restore` role rebuilds the app, without pointing the orchestrator at production.
It does not exercise the batch (step-ca-first ordering, the abort when step-ca
fails, minecraft's two-phase restore); the automated scenarios cover that logic
against a throwaway target. Data path and orchestration are both covered, never
both at once.

## Results

Results are not kept in this repository. Each drill is recorded, dated, in the maintainer's private drill record, with the apps it restored and the source of each archive, and what it finds is made here as a change to the procedure it exposed. The cadence the record is checked against is in [`exercises.md`](exercises.md#the-exercises).
