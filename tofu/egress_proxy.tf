# The trusted tier's egress proxy, VM 452 in VLAN 45 (ADR 0116). It serves the management zone, so
# a tofu apply from the operator host reaches the state bucket through it. Its addresses are fixed by the VMID:
# 192.168.45.2, which the gateway's play admits the operator hosts to on the proxy port and SSH. The play and
# the VM's configuration (ansible/roles/egress_proxy) are applied after the VM is built, not here.
module "egress_proxy_trusted" {
  source          = "./modules/proxmox_ubuntu_vm"
  node_name       = var.proxmox_node
  vm_id           = 452
  name            = "egress-trusted"
  template_vm_id  = module.ubuntu_template.vm_id
  cores           = 2
  memory_mb       = 2048
  disk_gb         = 16
  admin_username  = "egressadmin"
  dns_domain      = var.dns_domain
  ssh_public_keys = var.ansible_ssh_public_keys
}
