# QEMU Guest Agent

Installs `qemu-guest-agent` so Proxmox can read the VM's IP/hostname and
issue a clean shutdown instead of a hard power-off.

## The Proxmox option

The `proxmox_ubuntu_vm` module enables the option for every VM it builds,
except the canaries, which are in no Ansible group and so never get the
package (`guest_agent = false`). The operator host is in no managed group
either, but keeps the option on: `playbooks/operator-host.yaml` runs this role
on it. The module does not wait for the agent, so an
apply succeeds on a VM that does not run it yet.

Install the package before shutting down or restarting a VM from Proxmox:
with the option on and no agent running, both time out and fail.

The module never restarts a VM to apply an update
(`reboot_after_update = false`). A change that needs a restart is left pending,
with a warning from the apply. The agent's virtio device appears only after the
VM is shut down and started again from Proxmox; a reboot inside the guest does
not add it. Do one VM at a time. Restarting `security` seals OpenBao.

## Why there's no enable/start task

The package ships `qemu-guest-agent.service` as a "static" unit:

```ini
[Unit]
BindsTo=dev-virtio\x2dports-org.qemu.guest_agent.0.device
After=dev-virtio\x2dports-org.qemu.guest_agent.0.device

[Service]
ExecStart=-/usr/sbin/qemu-ga
Restart=always
RestartSec=0

[Install]
```

There's no `WantedBy=` in `[Install]`, so `systemctl enable` has nothing
to symlink — systemd itself reports the unit isn't "meant to be enabled
or disabled using systemctl" (`is-enabled` reports `static`, not
`enabled`; confirmed against the real Ubuntu package). Activation
instead comes from `/usr/lib/udev/rules.d/60-qemu-guest-agent.rules`,
which sets `SYSTEMD_WANTS=qemu-guest-agent.service` the moment the VM's
virtio-serial channel device appears. The package's own `postinst`
already fires that trigger once on install, and udev repeats it on
every later boot.

Forcing `state: started` on top of that adds nothing on a correctly
configured VM (already active by the time Ansible runs) and hard-fails
on any host where the channel isn't present — a Proxmox VM with "QEMU
Guest Agent" left unchecked, or a plain container. That failure mode
isn't something Ansible can fix from inside the guest, so the role
doesn't try: if the agent never comes up, check the VM's Proxmox
options first, not this role.

## Verifying on a real host

```sh
systemctl status qemu-guest-agent   # active (running) once the channel exists
systemctl is-enabled qemu-guest-agent   # reports "static", not "enabled" - expected
```
