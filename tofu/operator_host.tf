# The operator host, VM 252 in VLAN 25 (ADR 0058). It configures itself, so it is not in the
# ansible_hosts output and no deploy or maintenance play reaches it. The keys are the public halves of
# the maintainer's two hardware-backed keys. With none set no VM is declared, so emptying the
# variable on a built host plans its destruction.
module "operator_host" {
  count           = length(var.operator_host_ssh_public_keys) > 0 ? 1 : 0
  source          = "./modules/proxmox_ubuntu_vm"
  node_name       = var.proxmox_node
  vm_id           = 252
  name            = "operator-host"
  template_vm_id  = module.ubuntu_template.vm_id
  admin_username  = "opadmin"
  dns_domain      = var.dns_domain
  ssh_public_keys = var.operator_host_ssh_public_keys

  # The trusted tier's proxy keys the operator host's allowlist by the address it sends from, which the
  # node's filter holds to the VM's own (ADR 0116).
  ip_filter = true
}
