# Ubuntu VMs

How Tofu builds the Ubuntu hosts: a cloud-init template made from a prepared
image, a VM module that derives everything the
[VMID scheme](../vm-provisioning.md#vmid--vlan--ip-scheme) fixes, and the scratch
root for throwaway VMs. The root module declares the template, the five hosts and the [egress proxy](#egress-proxy-vm), and the [operator host](#operator-host-vm) when it has keys
([`tofu/main.tf`](../../../../tofu/main.tf)); sizes are in their module calls.

```mermaid
flowchart LR
    prep["prepare_image.sh<br/>(operator host)"] -- "qcow2 + .sha256, scp" --> img[("tofu-images<br/>import/")]
    img --> tpl["proxmox_ubuntu_template<br/>1XX template"]
    tpl -- clone --> vm["proxmox_ubuntu_vm<br/>one per host"]
    vm -- "inventory_entry" --> gen["tofu_inventory"] --> inv["tofu-hosts.yaml"]
```

## Network at first boot

The VM module sets the NIC's deterministic MAC and an `ip_config` holding a
static IP (the VMID-derived address), gateway and nameservers. Proxmox renders the
cloud-init `network-config` from them, matching the NIC by its MAC. No DHCP is
involved, so a rebuilt VM never races an address it picked up before Ansible could
connect, and Kea is not part of it. A hand-written `network-config` would be an
uploaded snippet the provider writes over SSH to the node; `ip_config` needs only
the API token.

## Modules

| Module | Builds | Notes |
| :--- | :--- | :--- |
| `tofu/modules/proxmox_ubuntu_template` | The cloud-init template, in the 1XX range next to the Windows templates (103–105) | `vm_id` defaults to a free ID in 1XX. Takes `image_url` with `image_checksum` (Proxmox downloads), or `image_volume_id` alone (`<datastore>:import/<name>.qcow2`, a volume already on the node); rejects both or neither |
| `tofu/modules/proxmox_ubuntu_vm` | One VM, cloned from the template | Derives VLAN tag, `/24` address with `.1` as gateway, and MAC from `vm_id`. Enables the [guest agent option](../qemu-guest-agent.md#the-proxmox-option) unless `guest_agent = false`, and never restarts the VM to apply an update |

The root module passes `image_volume_id`: the copy
[`prepare_image.sh`](#prepared-image) builds from the dated release directory and
SHA-256 in `ubuntu_image_url` and `ubuntu_image_checksum`
([`tofu/variables.tf`](../../../../tofu/variables.tf)), named
`<image name>-<release directory>-prepared-<timezone>.qcow2` on
`image_datastore_id`. The zone comes from the `timezone` variable (default
`Asia/Singapore`, the inventory's `server_timezone`), and the
`ubuntu_image_prepare_command` output prints the command for the current pin.

### The VM module

| Aspect | Behaviour |
| :--- | :--- |
| Accepts | A `vm_id` in 2XX to 5XX whose remainder after dividing by 50 is 02 to 49 (not the reserved `X00`, `X50` or the gateway `X01`, `X51`) |
| Nameservers | The VLAN's gateway by default; `dns_servers` replaces them |
| Search domain | `dns_domain`, the lab's internal zone, with no default: a VM with no search domain gets a copy of the node's own |
| Sizing | `cores`, `memory_mb`, `disk_gb` default in [`variables.tf`](../../../../tofu/modules/proxmox_ubuntu_vm/variables.tf); a larger host overrides them |
| Address filter | `ip_filter`, off by default: [the node's per-VM filter](#the-address-filter) |
| Outputs | `vm_id`, `hostname`, `datastore_id`, `ip_address`, `mac_address`, `ip_filter_address` (the address the filter holds, or null) and `inventory_entry` (the one the [inventory generator](../vm-provisioning.md#tofu--ansible-handoff) reads) |

```hcl
module "services" {
  source          = "./modules/proxmox_ubuntu_vm"
  node_name       = var.proxmox_node
  vm_id           = 203
  name            = "services"
  template_vm_id  = module.ubuntu_template.vm_id
  admin_username  = "svcadmin"
  dns_domain      = var.dns_domain
  ssh_public_keys = var.ansible_ssh_public_keys
}
```

`dns_domain` and `ssh_public_keys` come from the `dns_domain` and
`ansible_ssh_public_keys` variables, which the
[credentials file](state-and-credentials.md#credentials-file) sets.

### The address filter

A consumer of an [egress proxy](../egress-proxy.md) is keyed there by the address it sends from, and a VM sharing its VLAN could send as that address unless the node refuses it. With `ip_filter = true` the module turns on the firewall of the VM's NIC, makes the ipset `ipfilter-net0` holding the VM's own address, and then turns on the VM's firewall with `ipfilter`. The VM's input and output policies are `ACCEPT`, so the filter is the only rule this adds. The ipset is made first, since a filter over an empty set drops every packet the VM sends. The node drops an IPv4 packet the VM sends from another address and passes those from its own.

The node applies none of this unless the datacenter firewall is on (`enable: 1` in `/etc/pve/firewall/cluster.fw`, `pvesh get /cluster/firewall/options` at the node), which Tofu does not manage: setting it in Tofu would reset the policies the node holds. The VM's firewall resources are written with the `VM.Config.Network` privilege of the token's `/vms` path ([`state-and-credentials.md`](state-and-credentials.md#proxmox-api-token)). The operator host carries the filter. A VM that is no consumer does not.

### Replacing the template

The provider imports a disk only when it creates it and ignores a changed
`import_from` on an existing one, so the template resource is replaced whenever
the module's image inputs change.

| What changes | Why the template is replaced |
| :--- | :--- |
| The image pin | It names a new volume |
| `timezone` | The zone is part of the image's name |
| Template built from a download, first apply under the tracking resource | The tracking resource is new |

- Tofu destroys the old template before it creates the new one, so the image volume
  has to be on the node first (`pvesm list tofu-images --content import`).
- Replacing the template does not touch its clones, which hold their own disks, but
  a clone cannot be created while the template is absent.

### Firmware

The template and its clones are `q35` machines booting UEFI (`ovmf`) from a `4m`
EFI disk on the VM datastore with the distribution and Microsoft keys pre-enrolled,
so secure boot is on. The clone repeats the firmware and the EFI disk, because the
provider otherwise plans SeaBIOS and a `2m` disk over the template's, and a
different EFI disk type replaces the VM. The OPNsense module does not set firmware.

### Storage

| Storage | Holds | Why |
| :--- | :--- | :--- |
| `local-lvm` (NVMe) | VM disks | Performance |
| `backup` (HDD) | `storage`'s disk only | It holds the on-site copy of every backup, so it must not share a disk with the hosts it protects |
| `tofu-images` | The Ubuntu cloud image and the OPNsense ISO/image | Small one-time downloads; a directory storage that holds only ISO and import content |

`tofu-images` is created once on the node:

```sh
pvesm add dir tofu-images --path /var/lib/tofu-images --content iso,import
```

Deleting a stored file takes `Datastore.Allocate`, which gives full access to every
volume on a storage, so the token holds it on this storage only
([Proxmox API token](state-and-credentials.md#proxmox-api-token)). Bumping an image
URL replaces the download, and the old file goes with it. Disks are imported from it
through the API alone; the other route, `file_id` on an `iso` download, needs SSH to
the node. The provider's docs say a `.qcow2` file name is rejected by Proxmox before
8.4.

### Tests

`tofu -chdir=tofu test` checks the VMID-derived values and the input rules against a
mocked provider, so it needs no node or credentials. A new `run` block with its own
`module` source needs `tofu init` again before it is found. The `tofu-checks` CI job
runs it with the format check, `init` and `validate` on every change under `tofu/`
([`pipeline.md`](../../engineering/ci/pipeline.md#jobs)); run `tofu fmt -recursive`
before pushing.

## Prepared image

Every Ubuntu VM is cloned from a template built from a prepared copy of the cloud
image. The script changes three things, fixed once in the image and not on each
host: the initramfs, cloud-init's hosts template, and the timezone.

```text
prepare_image.sh IMAGE_URL IMAGE_CHECKSUM OUT_DIR TIMEZONE
```

The `ubuntu_image_prepare_command` output prints this command for the current pin
([Modules](#modules)). The script is in `tofu/modules/proxmox_ubuntu_template/`.

It runs as root or a user with `sudo` (whose password it asks for before it
downloads anything), on a host with `curl`, `qemu-img` and util-linux (`losetup`,
`lsblk`, `blkid`, `mount`, `chroot`), and needs about 8 GB free in `OUT_DIR`
(`MIN_FREE_KB`). It writes
`OUT_DIR/<image name>-<release directory>-prepared-<timezone>.qcow2` as a compressed
qcow2 with its SHA-256 in `<file>.sha256`. The template imports the copy from the
node's `tofu-images` storage: copy it to `/var/lib/tofu-images/import/` on the node
(`scp`), check the `.sha256` there, then apply.

| Change | Why it is in the image |
| :--- | :--- |
| [Initramfs without networking](#initramfs-without-networking) | A stock image's initramfs brings every NIC up with DHCP before cloud-init runs |
| [Hosts template](#hosts-template-and-timezone) | A container resolved the host's own name to loopback |
| [Timezone](#hosts-template-and-timezone) | A host left on UTC runs its `OnCalendar` timers hours away from the containers' cron schedules |

### Initramfs without networking

The 26.04 cloud image builds its initramfs with dracut. Dracut's `systemd-networkd`
module runs in the initramfs and, with no `ip=` option on the kernel command line,
copies `dracut-default.network` to
`/run/systemd/network/zzzz-dracut-default.network`, which asks every NIC for DHCP
before cloud-init runs.

That breaks the static address: cloud-init fails to rename the NIC
(`[busy] Error renaming ... from ens18 to eth0`), its netplan files match no device,
and the VM keeps the DHCP lease instead of the `ip_config` address
([cloud-init issue 6887](https://github.com/canonical/cloud-init/issues/6887)). Kea
serves no VLAN 20 once the gateway play has run, so such a VM would have no address
at all.

dracut includes the module only when another module needs the network, and the
image's generic initramfs has two: `dyn-netconf` and `iscsi`. Both have to be
omitted; omitting `dyn-netconf` alone leaves the file in a generic build.

What the script does:

1. Downloads the image and checks it against the SHA-256, converts it to a raw disk
   on a loop device, and mounts the partition labelled `cloudimg-rootfs`, the one
   labelled `BOOT` when there is one, and `/dev`, `/proc` and `/sys`. Only the loop
   device's own partitions are searched for labels, since the build host can carry
   the same ones.
2. Binds a directory of its work directory over the image's `/var/tmp`, because
   dracut builds the initramfs there and the image's root file system has almost no
   free space until the first boot grows it.
3. Writes `omit_dracutmodules+=" dyn-netconf iscsi "` to
   `/etc/dracut.conf.d/99-no-initrd-network.conf` and regenerates every initramfs
   with `dracut --regenerate-all --force --no-hostonly --no-hostonly-cmdline`, since
   a chroot sees the build host's devices and a host-only initramfs would fit the
   host instead of the VMs.

The dracut configuration stays in the image, so a later kernel update regenerates
its initramfs without the modules. That regeneration is host-only and holds no
networking at all, so the `/boot` of a VM that has already upgraded a kernel does not
show what its first boot ran; the first boot's journal (`journalctl -b -1`) does.

| The script stops, writing nothing to `OUT_DIR`, when | Because |
| :--- | :--- |
| The image has no dracut | The step does not apply |
| No initramfs lists `systemd-networkd` before the change | The image no longer needs the step |
| Any initramfs lists an omitted module or `systemd-networkd` afterwards | Another module then needs the network, and the omit list needs that module too |
| A listing fails | The result cannot be checked |

On every exit path it unmounts in reverse order, detaches the loop device and removes
its work directory, except that a failed unmount leaves the directory in place, since
removing it over a mount would delete the image's files and the host's `/dev`
entries.

### Hosts template and timezone

A VM has a fully qualified name from its search domain and cloud-init's
`manage_etc_hosts` on, so cloud-init renders `/etc/hosts` from
`/etc/cloud/templates/hosts.debian.tmpl` at every boot with the line
`127.0.1.1 {{fqdn}} {{hostname}}`. `systemd-resolved` answers lookups from
`/etc/hosts`, and Docker's DNS for containers forwards to it, so a container on the
host resolved the host's own name to an address that is loopback inside the
container. Tinyauth could not reach lldap, which it addresses by a CNAME to the
host's name. The script rewrites the line to `127.0.1.1 {{hostname}}`, matching the
whole line, and stops when the template no longer has it, so an upstream change
cannot leave the fully qualified name in place.

It also sets `/etc/localtime` and `/etc/timezone` to `TIMEZONE`, and stops when the
image has no such zone. `server_timezone` reaches containers as `TZ`, and a host left
on UTC would run the `OnCalendar` schedules of its systemd timers hours away from the
containers' cron schedules: the cloud sync that follows the backups, the certificate
renewal heartbeat and the expiry checks. The zone is part of the image's name, so
another zone is another volume and the template is replaced.

## Canary VMs

[`tofu/canaries.tf`](../../../../tofu/canaries.tf) builds the canaries of the [network boundary checks](../network-boundary-checks.md): one small VM per zone, from the same module and template as the hosts, so the zone's flows can be tried from inside it. A canary holds no credential and runs nothing of its own. It is not in `ansible_hosts`, so no Ansible group or role reaches it.

| Aspect | Behaviour |
| :--- | :--- |
| Which zones | The `canary_vm_ids` map, one entry per zone that has a canary. A zone is added once the gateway admits the runner's host to the canary's address on 22 |
| VMID and address | The host part is 08, clear of the gateway and the DHCP pool, so the services canary is VMID 208 at `192.168.20.8` and the desktops canary VMID 408 at `192.168.40.8`. The address is the zone's `canary` in the flow list |
| Login | The admin user `canary`, with `canary_ssh_public_keys`. The key is the runner's own, not the one Ansible uses. With no key set, no canary is built |
| Size | 1 core, 1 GiB, 8 GiB disk |

Zones without a canary yet: management, isolated, experimental and the DMZ need a row in the gateway's policy that admits the runner's host to the canary's address.

## Operator host VM

[`tofu/operator_host.tf`](../../../../tofu/operator_host.tf) declares the [operator host](../operator-host.md) in the root module, from the same module and template as the hosts. It is not in the `ansible_hosts` output, since the host configures itself, so no Ansible group or inventory entry follows from it.

| Aspect | Behaviour |
| :--- | :--- |
| VMID and address | 252, at `192.168.25.2` in VLAN 25 |
| Login | The admin user `opadmin`, with `operator_host_ssh_public_keys`: the public halves of the two hardware-backed keys, at least two distinct `sk-ssh-ed25519@openssh.com` keys or none |
| With no key set | No VM is declared. Removing the keys from a host that exists plans its destruction |
| Address filter | On: the node drops what it sends from any other address ([the address filter](#the-address-filter)) |
| Size | The module's defaults: 2 cores, 2 GiB, 32 GiB disk |
| Guest agent | On, as for every host. `playbooks/operator-host.yaml` installs the package, since the host is in no managed group |

## Egress proxy VM

[`tofu/egress_proxy.tf`](../../../../tofu/egress_proxy.tf) declares the trusted tier's [egress proxy](../egress-proxy.md#the-proxy) in the root module, from the same module and template as the hosts. Unlike the operator host it is in the `ansible_hosts` output, as `egress-trusted`, so the generated inventory addresses it.

| Aspect | Behaviour |
| :--- | :--- |
| VMID and address | 452, at `192.168.45.2` in VLAN 45 |
| Login | The admin user `egressadmin`, with `ansible_ssh_public_keys` as the other hosts |
| Size | 2 cores, 2 GiB, a 16 GiB disk |

## Scratch Ubuntu VM

`tofu/scratch/ubuntu` is a second root for one throwaway Ubuntu VM, for work that
needs a real VM and keeps nothing of it. It clones the template through
`proxmox_ubuntu_vm`, tags the VM `scratch`, and shares the main root's provider pin
and lock file through symlinks, as the [scratch gateway](opnsense-scratch-gateway.md)'s
root does. Its state and provider directory live outside the checkout. Its `ssh`
output names the static address. A [scratch run](../scratch-gateway-runs.md#the-canary-vm) can build
one as a zone's canary and tear it down again.

| Input | Notes |
| :--- | :--- |
| `vm_id` | No default. Picks the zone, because the module derives the VLAN from its block of 50. The VM reaches only what that zone's gateway rules allow: the gateway play gives VLAN 50 no access to the internet (`internet: false` in [`opnsense_gateway_zones`](../../../../ansible/roles/opnsense_gateway/defaults/main.yaml)). In a zone the play serves with Kea (host numbers 10 to 245, `opnsense_gateway_dhcp_pool`), a host part of 02 to 09 stays clear of the pool |
| `lan_bridge` | `vmbr1`, the lab's VLAN-aware bridge. The scratch gateway's isolated bridge (`vmbr9`) puts the VM behind a scratch gateway built with the VM's VLAN in `SEED_VLANS` ([`opnsense-scratch-gateway.md`](opnsense-scratch-gateway.md#building-it)) |
| `ssh_public_keys`, `dns_domain` | No default |
| `cores`, `memory_mb`, `disk_gb` | 2, 2048 and 16 |
| `ip_filter` | `false`. On, the VM carries [the address filter](#the-address-filter), which a scratch VM uses to show the node dropping a spoofed source |

From the repo root, with the [credentials file](state-and-credentials.md#credentials-file):

```sh
# paste alone; it waits for the internal zone and the SSH public key
read -r -p 'internal zone: ' zone; read -r -p 'public key: ' public_key
```

```sh
umask 077
out="$HOME/scratch-vm"
mkdir -p "$out"
export TF_DATA_DIR="$out/.terraform"
printf '%s\n' 'vm_id = 502' "dns_domain = \"$zone\"" \
  "ssh_public_keys = [\"$public_key\"]" > "$out/scratch.tfvars"
cd tofu/scratch/ubuntu
tofu init -backend=false -input=false -lockfile=readonly
tofu apply -state="$out/terraform.tfstate" \
  -var-file="$HOME/.config/tofu/credentials.tfvars" -var-file="$out/scratch.tfvars"
tofu output -state="$out/terraform.tfstate" ssh
```

To remove the VM and its disks, leaving the template, from `tofu/scratch/ubuntu`
with the same shell variables:

```sh
tofu destroy -state="$out/terraform.tfstate" \
  -var-file="$HOME/.config/tofu/credentials.tfvars" -var-file="$out/scratch.tfvars"
```
 A VM left running keeps its cores and memory, so
destroy it when the work is done. The API token's role already covers it, since the
VM is a clone like any other.

### Showing the filter drops a spoofed address

A scratch VM that sends as another address is dropped, and one that sends as its own is not. Build one in VLAN 40 with the filter (VMID 420 is `192.168.40.20`), then ask the gateway for an echo from the VM's own address and from another address in the VLAN. The gateway answers an echo from a desktops address.

```sh
# operator host, repo root: paste alone; it waits for the internal zone and the SSH public key
read -r -p 'internal zone: ' zone; read -r -p 'public key: ' public_key
```

```sh
# operator host, repo root
umask 077
out="$HOME/scratch-vm"
mkdir -p "$out"
export TF_DATA_DIR="$out/.terraform"
printf '%s\n' 'vm_id = 420' 'ip_filter = true' "dns_domain = \"$zone\"" \
  "ssh_public_keys = [\"$public_key\"]" > "$out/scratch.tfvars"
cd tofu/scratch/ubuntu
tofu init -backend=false -input=false -lockfile=readonly
tofu apply -state="$out/terraform.tfstate" \
  -var-file="$HOME/.config/tofu/credentials.tfvars" -var-file="$out/scratch.tfvars"
```

```sh
# operator host, in tofu/scratch/ubuntu: the first ping, from the VM's own address, is answered; the second, from another address in the VLAN, is not
ssh "scratch@192.168.40.20" 'sudo ip addr add 192.168.40.21/24 dev "$(ip -o -4 route show default | cut -d" " -f5)"; ping -c 2 -W 2 -I 192.168.40.20 192.168.40.1; ping -c 2 -W 2 -I 192.168.40.21 192.168.40.1'
```

The same two pings on a VM built with `ip_filter = false` are both answered. Destroy the VM as above when done.
