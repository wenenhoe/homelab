# Operator host

The operator host is VM 252 in VLAN 25 (`192.168.25.2`): a small headless VM that becomes the controller, reached over SSH only from the maintainer's laptop with a hardware-backed key. [ADR 0058 (Operator work host)](../../decisions/0058-operator-work-host.md) holds the reasoning. This page is what the repository builds of it: the route to it, the VM and the `operator_host` role. Moving the toolchain and the credentials onto it is a separate piece of work, so the host holds neither yet.

```mermaid
flowchart LR
    laptop["Laptop<br/>FIDO2 key, PIN and touch"] -- "tcp 22, over the tailnet route" --> router["Subnet router<br/>VLAN 20"]
    router -- "tcp 22, the one gateway rule that admits it" --> host["Operator host<br/>192.168.25.2"]
```

## Reaching it

- **The tailnet.** The policy grants the laptop alone `tcp:22` to `192.168.25.0/24`, and the router advertises that route ([`tailnet-policy.md`](tailnet-policy.md#flows), [`network-infra.md`](network-infra.md#adding-a-route)).
- **The gateway.** VLAN 25 is the `management` zone, default-deny. The one rule that admits the router is to `192.168.25.2` on 22 ([zone policy](tofu/opnsense-gateway.md#zone-policy)), so the coding-agent VLAN and every other zone have no path to it.
- **The key.** One `ed25519-sk` key for each of the maintainer's two tokens, made with `-O verify-required`. The private half never leaves the token.

## Building the VM

The VM is declared in the main Tofu root ([`ubuntu-vms.md`](tofu/ubuntu-vms.md#operator-host-vm)), so its state is the root's, in the state bucket with the other hosts. The admin user is `opadmin`, the user the role's inputs name. Both public keys go in as `operator_host_ssh_public_keys`, so the first login already needs a token.

Add the variable to the [credentials file](tofu/state-and-credentials.md#credentials-file), with the two public keys the laptop's `.pub` files hold:

```sh
# controller, repository root: paste alone; it waits for the two public keys
read -r -p 'public key A: ' key_a; read -r -p 'public key B: ' key_b
```

```sh
# controller, same shell: paste once the prompts above are answered
printf 'operator_host_ssh_public_keys = ["%s", "%s"]\n' "$key_a" "$key_b" >> "$HOME/.config/tofu/credentials.tfvars"
```

Tofu runs from the repository root with the state directory outside the checkout and the [backend environment](tofu/state-and-credentials.md#backend-environment) sourced, in the same shell as every command after it ([`vm-provisioning.md`](vm-provisioning.md#running)):

```sh
# controller, repository root: paste alone; it sets up the shell and initialises the backend
umask 077
export TF_DATA_DIR="$HOME/.cache/tofu/homelab"
. ~/.config/tofu/state-backend.env
tofu -chdir=tofu init
```

The plan declares one VM and changes nothing else:

```sh
# controller, same shell: paste alone
tofu -chdir=tofu plan -var-file="$HOME/.config/tofu/credentials.tfvars"
```

```sh
# controller, same shell: paste alone; it shows the plan and waits for "yes"
tofu -chdir=tofu apply -var-file="$HOME/.config/tofu/credentials.tfvars"
```

```sh
# controller, repository root: paste after the apply; it pushes the encrypted copy of the state
tools/tofu_state/state-copy-push.sh
```

## The role

`ansible/roles/operator_host` is applied by `playbooks/operator-host.yaml` to the `operator_host` group, whose one host, `operator-host`, uses a local connection: the host configures itself. The group is in none of `managed_hosts`, `app_hosts` or `patched_hosts`, so no deploy or maintenance play reaches it. The role:

- refuses any machine that does not hold `operator_host_address` among its IPv4 addresses, so a run from the controller or the laptop stops before it changes anything;
- writes `/etc/ssh/operator-host-keys/opadmin`, root's file in a directory of its own, with each key as `verify-required sk-ssh-ed25519@openssh.com ...`, so the admin user cannot add a key and the PIN and touch are required by the host and not only by the client;
- writes `/etc/ssh/sshd_config.d/00-operator-host.conf`: only `opadmin`, no root login, `publickey` alone, no passwords, `sk-ssh-ed25519@openssh.com` as the only accepted key type, the key file above as the only one read, and no agent, TCP or X11 forwarding. The key file is written first, and `sshd -t` checks the drop-in before it is installed;
- applies the [hardening baseline](host-hardening.md), which gives it unattended security updates. Nothing reboots it for a kernel update: the maintainer does.

The VM's agent option is on from its first boot, like every host's. The host is in no managed group, so the playbook runs the [`qemu_guest_agent`](qemu-guest-agent.md) role on it after this one, and Proxmox can then read its address and shut it down cleanly.

| Input | Where | Notes |
| :--- | :--- | :--- |
| `operator_host_address` | `group_vars/operator_host.yaml` | One literal IPv4 address, the host's own |
| `operator_host_admin_user` | `group_vars/operator_host.yaml` | A plain non-root user name, which the VM's build created |
| `operator_host_authorized_keys` | `-e @file` at the run | The two public keys, none with options. At least two distinct keys, so one lost token cannot lock the host out. Not kept in the repository |

## Applying the role

On the host, once, install the repository's pinned `uv` and the Ansible environment. The `uv` release and its checksum are read from the `cd_agent` role's defaults, the values that role installs:

```sh
# operator host: paste alone; it clones the repository and installs the pinned uv
git clone https://github.com/wenenhoe/homelab.git && cd homelab
version=$(sed -n 's/^cd_agent_uv_version: "\(.*\)"$/\1/p' ansible/roles/cd_agent/defaults/main.yaml)
sha256=$(sed -n 's/^cd_agent_uv_sha256: "\(.*\)"$/\1/p' ansible/roles/cd_agent/defaults/main.yaml)
dir=$(mktemp -d)
curl -fsSL -o "$dir/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/${version}/uv-x86_64-unknown-linux-gnu.tar.gz"
echo "${sha256}  $dir/uv.tar.gz" | sha256sum -c
mkdir -p "$HOME/.local/bin"
tar -xzf "$dir/uv.tar.gz" --strip-components=1 -C "$HOME/.local/bin"
rm -rf "$dir"
```

```sh
# operator host, repository root: paste alone
export PATH="$HOME/.local/bin:$PATH"
uv sync --locked --no-dev
uv run ansible-galaxy collection install -r ansible/requirements.yml
```

Then apply the role. The keys are public, so they go in a temporary file:

```sh
# operator host, repository root: paste alone; it waits for the two public keys
read -r -p 'public key A: ' key_a; read -r -p 'public key B: ' key_b
```

```sh
# operator host, same shell: paste once the prompts above are answered
umask 077
keys=$(mktemp)
printf '%s\n' 'operator_host_authorized_keys:' "  - $key_a" "  - $key_b" > "$keys"
cd ansible
uv run ansible-playbook playbooks/operator-host.yaml -e "@$keys"
rm -f "$keys"
```

Run it twice: the second run changes nothing. The role's Molecule scenarios cover it ([`molecule-testing.md`](../testing/molecule-testing.md)).

## The shell on the host

The role configures SSH and the baseline and does not touch the operator's shell. The profile the controller needs is the one [`vm-provisioning.md`](vm-provisioning.md#running) describes: `TF_DATA_DIR` outside the checkout and the `TF_CLI_ARGS_<command>` loop that adds `-var-file`. Put it in `~/.bashrc` on the host, with the `uv` directory:

```sh
# operator host: paste alone; it appends the pinned uv's directory to the interactive shell's profile
printf '%s\n' 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
```

With the profile set, the explicit `-var-file` in the commands on this page is redundant: Tofu reads the same file twice and the result is the same. The credentials file itself is a credential and arrives with the controller's other credentials, not through the role.

## Verifying

From the laptop, with one token inserted, each of these asks for the PIN and a touch. A login with no token fails, and so does one with an ordinary software key:

```powershell
# laptop, PowerShell: paste alone, with token A inserted; it waits for the PIN and a touch
ssh -o IdentitiesOnly=yes -i "$HOME\.ssh\operator_a" opadmin@192.168.25.2 'hostname; id -un'
```

```powershell
# laptop, PowerShell: paste alone, with token B inserted
ssh -o IdentitiesOnly=yes -i "$HOME\.ssh\operator_b" opadmin@192.168.25.2 'hostname; id -un'
```

```powershell
# laptop, PowerShell: paste alone, with no token inserted; it must fail, with exit code 255
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$HOME\.ssh\operator_a" opadmin@192.168.25.2 'hostname'; "exit $LASTEXITCODE"
```

On the host, the effective configuration and the packages. No desktop, browser or other software that handles untrusted content is installed, and no push credential is on it:

```sh
# operator host: paste alone
sudo sshd -T -C user=opadmin,addr=192.168.20.2,host=probe,laddr=192.168.25.2,lport=22 | grep -E '^(allowusers|authenticationmethods|pubkeyacceptedalgorithms|passwordauthentication|authorizedkeysfile) '
dpkg -l | grep -E 'ubuntu-desktop|gnome-shell|firefox|chromium' || echo "no desktop or browser"
```
