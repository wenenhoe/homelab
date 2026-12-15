---
id: PROJ-operator-host
title: Operator Host
type: project
status: building
blocked: false
summary: A headless VM in VLAN 25, reachable only from the maintainer's laptop, with its network rules, tailnet route and hardened baseline, ready to take the controller.
decision: ADR-0058/0
allowed_paths:
  - ansible/roles/operator_host/**
  - ansible/playbooks/operator-host.yaml
  - ansible/inventory/inventory.yaml
  - ansible/inventory/group_vars/operator_host.yaml
  - ansible/inventory/group_vars/all/main.yaml
  - ansible/inventory/host_vars/tailscale.yaml
  - ansible/molecule-coverage/thresholds.yaml
  - docs/topics/infra/operator-host.md
  - docs/topics/infra/tailnet-policy.md
  - docs/topics/infra/network-infra.md
  - docs/topics/infra/vm-provisioning.md
  - docs/topics/infra/host-hardening.md
  - docs/topics/infra/tofu/opnsense-gateway.md
also_implements:
  - ADR-0043/0
super_project: controller-separation
---

# Operator Host

Builds the small host that will run the controller away from the workstation: the VLAN and its rules, the tailnet route and policy, the hardware-backed key, and the VM with its role. Staged because the network zone and the host are separate changes. Moving the controller's tooling and credentials onto it is [`operator-host-takeover.md`](operator-host-takeover.md), which starts once this host exists.

## Scope

VLAN 25 and its rules, the Tailscale route and ACL for it, the VM, and an `operator_host` role. Not in scope: the egress allowlist and moving the toolchain and credentials onto the host ([`operator-host-takeover.md`](operator-host-takeover.md)), setting up the laptop as the workstation ([`workstation-management.md`](workstation-management.md)), retiring VM 401 ([`vm-401-retirement.md`](vm-401-retirement.md)), and shrinking the credentials as the CD agent lands ([`cd-agent.md`](cd-agent.md), [`cd-agent-controller-approle-retirement.md`](cd-agent-controller-approle-retirement.md)).

Not in: `tools/`, `restore_all.py` and the playbooks, which the flows below were read from and this project does not edit.

## Decision

Implements [ADR 0058 (Operator work host)](../decisions/0058-where-operator-work-runs/revision-000.md), `approved`, with no open assumption. [`operator-host-takeover.md`](operator-host-takeover.md) names the same revision, and the last project to close sets it `accepted`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | VLAN 25 with default-deny rules built by hand, its tailnet grant, and the hardware-backed key | In progress | The laptop logs in to a scratch VM in the VLAN with a key on each token; the coding-agent VLAN and every other tailnet node cannot reach it |
| 2 | VM 252 and the `operator_host` role, applied locally, including the hardening baseline's role | Not started | The role converges idempotently, SSH accepts only the dedicated hardware-backed keys, both tokens log in to the operator host, and a login with no token present fails |

Stage status is `Not started`, `In progress`, or `Done`.

### Stage 1 — runbook

The order matters: the policy is saved before the route is advertised, and the route before anything is tried from the laptop. The maintainer does steps 1, 2, 4, 5 and 6 by hand, since each needs the console, a token or the node. Every address below is a lab subnet address; the tailnet's own addresses and the device names stay out of the repository, so the snippets name devices by role, as the policy's `hosts` section does ([`tailnet-policy.md`](../topics/infra/tailnet-policy.md#policy-sections)).

**What is already in place.** The gateway's play declares VLAN 25 as the `management` zone, default-deny, and carries the one rule this stage needs: the Tailscale router to `192.168.25.2` on 22, from the `services` zone ([`tailscale router to the operator host 252 over SSH`](../topics/infra/tofu/opnsense-gateway.md#zone-policy)). So the scratch VM below takes VMID 252, the address that rule names, and no rule is built by hand. The router source-NATs what it forwards, so the VM sees the router's address and not the laptop's; the laptop's identity is checked in the tailnet policy alone, which is why step 1 comes first. Before step 4, confirm in the OPNsense GUI that the rule is present and enabled.

1. **Save the policy.** Copy the current policy outside the repository, then add three entries and read the preview before saving ([`tailnet-policy.md`](../topics/infra/tailnet-policy.md#adding-a-grant-for-a-route) says why each is needed). The grant names the laptop alone, so the phone and tablet, which share the laptop's other grants, get none for this route:

   ```json
   "grants": [
     { "src": ["laptop"], "dst": ["192.168.25.0/24"], "ip": ["tcp:22"] }
   ],
   "autoApprovers": {
     "routes": { "192.168.25.0/24": ["tag:subnet-router"] }
   }
   ```

2. **Add the tests in the same save.** A test takes one address, so each is written at `192.168.25.2`, the host the route exists for. The console refuses a save in which one fails. `laptop`, `phone`, `tablet`, `node` and `router` are the names the policy's `hosts` section gives the devices of its [Devices](../topics/infra/tailnet-policy.md#devices) table:

   ```json
   "tests": [
     { "src": "laptop", "accept": ["192.168.25.2:22"],
       "deny": ["192.168.25.2:80", "192.168.25.2:443", "192.168.25.2:3389", "192.168.25.2:8006"] },
     { "src": "phone",  "deny": ["192.168.25.2:22", "192.168.25.2:443"] },
     { "src": "tablet", "deny": ["192.168.25.2:22", "192.168.25.2:443"] },
     { "src": "node",   "deny": ["192.168.25.2:22"] },
     { "src": "router", "deny": ["192.168.25.2:22"] }
   ]
   ```

   Keep the policy's existing tests. Once saved, check that one flow the edit leaves alone, such as the laptop's SSH to a VLAN 20 host, still works.

3. **Advertise the route.** Add `192.168.25.0/24` to `tailscale_node_advertise_routes` in `ansible/inventory/host_vars/tailscale.yaml`, then run the play against the router ([`network-infra.md`](../topics/infra/network-infra.md#adding-a-route)). The `autoApprovers` entry approves it without the console.

4. **Make the two keys.** On the laptop, one key for each token, with the token inserted for its own key and no other. The file written is a handle only that token can use. The PIN is typed at the prompt:

   ```powershell
   # laptop, PowerShell: paste alone; it waits for the token's PIN and a touch
   $key = "$HOME\.ssh\operator_a"; ssh-keygen -t ed25519-sk -O verify-required -C operator-a -f $key
   ```

   Run it again for the second token with the first removed, setting `$key` to `operator_b` and `-C operator-b`. Both `.pub` files are public. The second token stays offline as the spare.

5. **Build a scratch VM at VMID 252** from [`tofu/scratch/ubuntu`](../topics/infra/tofu/ubuntu-vms.md#scratch-ubuntu-vm) with both public keys, which puts it at `192.168.25.2` with the admin user `scratch`. The VM is built from the controller, which holds the [credentials file](../topics/infra/tofu/state-and-credentials.md#credentials-file). First print the two public keys on the laptop:

   ```powershell
   # laptop, PowerShell: paste alone; it prints the two public keys, one a line each
   Get-Content "$HOME\.ssh\operator_a.pub", "$HOME\.ssh\operator_b.pub"
   ```

   Then on the controller, from the repository root. The values the later blocks use are set here and stay in the shell:

   ```sh
   # controller, repository root: paste alone; it waits for the internal zone and the two public keys
   read -r -p 'internal zone: ' zone; read -r -p 'public key A: ' key_a; read -r -p 'public key B: ' key_b
   ```

   ```sh
   # controller, same shell: paste once the prompts above are answered
   umask 077
   repo=$(git rev-parse --show-toplevel)
   vmid=252
   out="$HOME/scratch-vm-$vmid"
   mkdir -p "$out"
   export TF_DATA_DIR="$out/.terraform"
   printf '%s\n' "vm_id = $vmid" "dns_domain = \"$zone\"" \
     "ssh_public_keys = [\"$key_a\", \"$key_b\"]" > "$out/scratch.tfvars"
   tofu -chdir="$repo/tofu/scratch/ubuntu" init -backend=false -input=false -lockfile=readonly
   ```

   ```sh
   # controller, same shell: paste alone; it shows the plan and waits for "yes"
   tofu -chdir="$repo/tofu/scratch/ubuntu" apply -state="$out/terraform.tfstate" \
     -var-file="$HOME/.config/tofu/credentials.tfvars" -var-file="$out/scratch.tfvars"
   ```

   ```sh
   # controller, same shell: paste after the apply finishes
   tofu -chdir="$repo/tofu/scratch/ubuntu" output -state="$out/terraform.tfstate" ssh
   ```

   Log in once with token A, from the laptop. The first connection asks to trust the host key, then the token asks for the PIN and a touch. `IdentitiesOnly` keeps ssh from offering any other key:

   ```powershell
   # laptop, PowerShell: paste alone; it waits for the PIN and a touch, then opens a shell on the scratch VM
   ssh -o IdentitiesOnly=yes -i "$HOME\.ssh\operator_a" scratch@192.168.25.2
   ```

   Inside that shell, make the host require the PIN and touch for both keys, and check that both lines carry it:

   ```sh
   # inside that shell: paste once its prompt is back
   sed -i 's/^sk-ssh-ed25519@openssh.com /verify-required &/' ~/.ssh/authorized_keys
   grep -c '^verify-required sk-ssh-ed25519@openssh.com ' ~/.ssh/authorized_keys
   exit
   ```

   The count is `2`.

6. **Try it.**

   **Token A and token B.** Insert one token and run its line; each asks for the PIN and a touch and prints the VM's name and `scratch`. Repeat with the other token and `operator_b`:

   ```powershell
   # laptop, PowerShell: paste alone, with token A inserted; it waits for the PIN and a touch
   ssh -o IdentitiesOnly=yes -i "$HOME\.ssh\operator_a" scratch@192.168.25.2 'hostname; id -un'
   ```

   **Neither token.** Remove both and run the same line without a prompt to answer. It must fail, with exit code 255:

   ```powershell
   # laptop, PowerShell: paste alone, with no token inserted
   ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$HOME\.ssh\operator_a" scratch@192.168.25.2 'hostname'; "exit $LASTEXITCODE"
   ```

   **The coding-agent VLAN.** The gateway lets the controller reach `192.168.30.2` on 22 and no other VLAN 30 address, so the probe VM takes VMID 302, which must be free. It gets a throwaway key held in the same directory as its state:

   ```sh
   # controller, same shell: paste alone; it builds the probe VM's key and variables
   vmid=302
   out="$HOME/scratch-vm-$vmid"
   mkdir -p "$out"
   export TF_DATA_DIR="$out/.terraform"
   ssh-keygen -q -t ed25519 -N '' -C probe -f "$out/probe"
   printf '%s\n' "vm_id = $vmid" "dns_domain = \"$zone\"" \
     "ssh_public_keys = [\"$(cat "$out/probe.pub")\"]" > "$out/scratch.tfvars"
   tofu -chdir="$repo/tofu/scratch/ubuntu" init -backend=false -input=false -lockfile=readonly
   ```

   ```sh
   # controller, same shell: paste alone; it shows the plan and waits for "yes"
   tofu -chdir="$repo/tofu/scratch/ubuntu" apply -state="$out/terraform.tfstate" \
     -var-file="$HOME/.config/tofu/credentials.tfvars" -var-file="$out/scratch.tfvars"
   ```

   Then, once the apply finishes, probe from inside the VLAN. The first line shows that the probe itself works by reaching the VM's own SSH port; the second must time out or be refused, with a non-zero exit code:

   ```sh
   # controller, same shell: paste after the apply finishes
   ssh -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -i "$out/probe" scratch@192.168.30.2 \
     'bash -c "</dev/tcp/127.0.0.1/22" && echo local-ok; timeout 5 bash -c "</dev/tcp/192.168.25.2/22"; echo "to-252 exit $?"'
   ```

   **The phone or tablet.** From either, open a TCP connection to `192.168.25.2` on 22 with any SSH client. It must be refused or time out.

   **Tear down.** Destroy both VMs, since stage 2 builds the real VM 252 at the same address. Each destroy shows its plan and waits for "yes", so paste them one at a time:

   ```sh
   # controller, same shell: paste alone; it waits for "yes"
   vmid=302
   out="$HOME/scratch-vm-$vmid"
   export TF_DATA_DIR="$out/.terraform"
   tofu -chdir="$repo/tofu/scratch/ubuntu" destroy -state="$out/terraform.tfstate" \
     -var-file="$HOME/.config/tofu/credentials.tfvars" -var-file="$out/scratch.tfvars"
   ```

   ```sh
   # controller, same shell: paste alone; it waits for "yes"
   vmid=252
   out="$HOME/scratch-vm-$vmid"
   export TF_DATA_DIR="$out/.terraform"
   tofu -chdir="$repo/tofu/scratch/ubuntu" destroy -state="$out/terraform.tfstate" \
     -var-file="$HOME/.config/tofu/credentials.tfvars" -var-file="$out/scratch.tfvars"
   ```

   ```sh
   # controller, same shell: paste after both destroys finish; it removes the state, the variables and the probe key
   rm -rf "$HOME/scratch-vm-252" "$HOME/scratch-vm-302"
   ```

When this stage is done, the same change describes the grant and the route in [`tailnet-policy.md`](../topics/infra/tailnet-policy.md) and [`network-infra.md`](../topics/infra/network-infra.md), which describe `main` and so wait until the policy is saved and the route is up.

### Stage 1 — required flows

Read from the playbooks, `tools/`, `restore_all.py`, and the docs. All are outbound from VLAN 25; the only inbound flow is SSH from the laptop's route.

| Destination | Port | Used for |
| :--- | :-: | :--- |
| Managed hosts, `tailscale` (VM 202), and later the coding-agent host and CD agent | 22 | Ansible, restore, provisioning |
| `security` | 8200 | OpenBao API (Ansible, `hvac`, `bao`) |
| `security` | 22 | Reading step-ca's root cert; `init.py` and `unseal.py` over paramiko |
| `storage` | 443, 8333 | S3 through Caddy for `restore_all.py`'s rclone |
| Proxmox node | 8006 | Tofu |
| OPNsense | HTTPS | The gateway's Ansible play, later |
| Internal DNS | 53 | The `internal.` and `lan.` zones |

Internet, over 443: GitHub (`git pull`, the `bao` binary, provider releases), PyPI, Ansible Galaxy, the OpenTofu registry, Ubuntu mirrors, Telegram, Cloudflare (API and R2), Backblaze B2, and Oracle Cloud (identity, object storage, and the Identity Domain URL).

## Acceptance criteria

- [ ] SSH to the operator host fails from a VM in the coding-agent VLAN, from any tailnet node other than the laptop, and from the laptop with no token present.
- [ ] The operator host runs no desktop, browser, or software that handles untrusted content, and holds no push credential.
- [ ] The host's network rules, route and role are described in `docs/topics/infra/operator-host.md`.
- [ ] The host's effective apt configuration passes the checks in [`host-hardening.md`](../topics/infra/host-hardening.md#verifying-a-host); the last project to close that names [ADR 0043 (Host hardening baseline)](../decisions/0043-host-os-hardening-baseline/revision-000.md) sets it `accepted`.

## Agent handoff

- **Allowed to change:** `allowed_paths` in the frontmatter.
- **Must not change:** other hosts' inventory entries, the `all.vars` SSH key, existing OpenBao policies.
- **Relevant files and interfaces:** `ansible/inventory/inventory.yaml`, `docs/topics/infra/network-infra.md`.
- **Required checks:** `pre-commit run --all-files`; the role's Molecule scenario.

## Risks

- OPNsense rules for VLAN 25 are carried by the gateway's play, in the [zone policy](../topics/infra/tofu/opnsense-gateway.md#zone-policy).
- The laptop is the workstation and holds the only key to this host. The key is hardware-backed, and losing both tokens means recovery through the Proxmox node.
- The node has limited headroom for another VM.
- A tailnet policy edit is tailnet-wide and can lock out access.

## Open items

- Tofu's flows come from the docs, not code, since no Tofu exists yet. The Proxmox provider may need SSH to the node for some resources; check when the Tofu skeleton lands.
- Whether VM 252 is built by hand or from the Tofu Ubuntu module ([`tofu/ubuntu-vms.md`](../topics/infra/tofu/ubuntu-vms.md#modules)); the VM is small enough to build by hand.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
