mock_provider "proxmox" {}

variables {
  node_name       = "pve"
  name            = "services"
  template_vm_id  = 106
  admin_username  = "svcadmin"
  dns_domain      = "internal.example.com"
  ssh_public_keys = ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItest test"]
}

run "derives_vlan_address_and_mac_from_the_vmid" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].vlan_id == 20
    error_message = "VMID 203 must be tagged with VLAN 20"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == "BC:24:11:00:CB:00"
    error_message = "VMID 203 must get the MAC BC:24:11:00:CB:00"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.168.20.3/24"
    error_message = "VMID 203 must get 192.168.20.3/24"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].gateway == "192.168.20.1"
    error_message = "the gateway must be .1 of the VM's VLAN"
  }

  assert {
    condition     = output.ip_address == "192.168.20.3" && output.mac_address == "BC:24:11:00:CB:00" && output.hostname == "services"
    error_message = "the outputs must carry the derived address, MAC and the name"
  }
}

run "enables_the_guest_agent_without_waiting_for_it" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.agent[0].enabled == true && proxmox_virtual_environment_vm.this.agent[0].wait_for_ip[0].disabled == true
    error_message = "the agent must be enabled, and no apply or refresh may wait for it"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.reboot_after_update == false
    error_message = "an apply must not restart a VM on its own"
  }
}

run "leaves_the_guest_agent_off_when_asked" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id       = 208
    guest_agent = false
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.agent[0].enabled == false
    error_message = "guest_agent = false must leave the agent off"
  }
}

run "keeps_the_templates_scsi_controller_and_disk_settings" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.scsi_hardware == "virtio-scsi-single"
    error_message = "the clone must not fall back to the schema's default SCSI controller"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.disk[0].iothread == true && proxmox_virtual_environment_vm.this.disk[0].discard == "on" && proxmox_virtual_environment_vm.this.disk[0].ssd == true
    error_message = "the clone's disk must repeat the template's iothread, discard and ssd settings"
  }
}

run "keeps_the_templates_uefi_firmware_and_efi_disk" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.bios == "ovmf"
    error_message = "the clone must not fall back to the schema's default SeaBIOS"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.efi_disk[0].type == "4m" && proxmox_virtual_environment_vm.this.efi_disk[0].datastore_id == "local-lvm"
    error_message = "the clone must repeat the template's 4m EFI disk, or the provider replaces the VM"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.efi_disk[0].pre_enrolled_keys == true
    error_message = "the clone must repeat the template's pre-enrolled keys, or the provider plans their removal"
  }
}

run "puts_the_efi_disk_on_the_chosen_datastore" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id        = 203
    datastore_id = "backup"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.efi_disk[0].datastore_id == "backup" && proxmox_virtual_environment_vm.this.disk[0].datastore_id == "backup"
    error_message = "the EFI disk must follow the system disk to the chosen datastore"
  }
}

run "takes_a_two_digit_host_part_from_the_last_two_digits" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 242
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.168.20.42/24"
    error_message = "VMID 242 must get 192.168.20.42/24"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == "BC:24:11:00:F2:00"
    error_message = "VMID 242 must get the MAC BC:24:11:00:F2:00"
  }
}

run "carries_a_vmid_above_255_into_the_first_mac_byte" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 506
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].vlan_id == 50
    error_message = "VMID 506 must be tagged with VLAN 50"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == "BC:24:11:01:FA:00"
    error_message = "VMID 506 must get the MAC BC:24:11:01:FA:00"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.168.50.6/24"
    error_message = "VMID 506 must get 192.168.50.6/24"
  }
}

run "puts_the_second_half_of_a_hundred_in_the_next_vlan_of_five" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 252
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].vlan_id == 25
    error_message = "VMID 252 must be tagged with VLAN 25"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == "BC:24:11:00:FC:00"
    error_message = "VMID 252 must get the MAC BC:24:11:00:FC:00"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.168.25.2/24"
    error_message = "VMID 252 must get 192.168.25.2/24"
  }
}

run "places_a_vmid_of_the_coding_agent_zone_in_vlan_30" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 302
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].vlan_id == 30
    error_message = "VMID 302 must be tagged with VLAN 30"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == "BC:24:11:01:2E:00"
    error_message = "VMID 302 must get the MAC BC:24:11:01:2E:00"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.168.30.2/24"
    error_message = "VMID 302 must get 192.168.30.2/24"
  }
}

run "places_a_vmid_of_the_dmz_zone_in_vlan_35" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 352
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].vlan_id == 35
    error_message = "VMID 352 must be tagged with VLAN 35"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == "BC:24:11:01:60:00"
    error_message = "VMID 352 must get the MAC BC:24:11:01:60:00"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.168.35.2/24"
    error_message = "VMID 352 must get 192.168.35.2/24"
  }
}

run "places_a_vmid_of_the_experimental_zone_with_internet_in_vlan_55" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 552
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].vlan_id == 55
    error_message = "VMID 552 must be tagged with VLAN 55"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == "BC:24:11:02:28:00"
    error_message = "VMID 552 must get the MAC BC:24:11:02:28:00"
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.168.55.2/24"
    error_message = "VMID 552 must get 192.168.55.2/24"
  }
}

run "resolves_through_the_gateway_by_default" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].dns[0].servers == tolist(["192.168.20.1"])
    error_message = "the default nameserver must be the VLAN's gateway"
  }
}

run "sets_the_search_domain_so_the_nodes_is_not_inherited" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].dns[0].domain == "internal.example.com"
    error_message = "the VM must get the caller's search domain"
  }
}

run "rejects_an_empty_search_domain" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id      = 203
    dns_domain = ""
  }

  expect_failures = [var.dns_domain]
}

run "takes_nameservers_from_the_caller" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id       = 203
    dns_servers = ["192.168.20.9"]
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].dns[0].servers == tolist(["192.168.20.9"])
    error_message = "dns_servers must replace the gateway default"
  }
}

run "tags_stay_sorted_because_proxmox_sorts_them" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
    tags  = ["docker", "zebra"]
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.tags == tolist(["docker", "tofu", "ubuntu", "zebra"])
    error_message = "tags must be sorted, or every plan shows a difference"
  }
}

run "rejects_the_reserved_vmid_zero" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 200
  }

  expect_failures = [var.vm_id]
}

run "rejects_the_gateway_vmid" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 201
  }

  expect_failures = [var.vm_id]
}

run "rejects_the_gateway_vmid_of_a_later_range" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 301
  }

  expect_failures = [var.vm_id]
}

run "rejects_the_reserved_vmid_of_a_second_half" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 250
  }

  expect_failures = [var.vm_id]
}

run "rejects_the_gateway_vmid_of_a_second_half" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 251
  }

  expect_failures = [var.vm_id]
}

run "rejects_a_vmid_past_the_last_vlan" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 602
  }

  expect_failures = [var.vm_id]
}

run "rejects_a_disk_smaller_than_the_template" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id   = 203
    disk_gb = 4
  }

  expect_failures = [var.disk_gb]
}

run "rejects_a_vm_without_ssh_keys" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id           = 203
    ssh_public_keys = []
  }

  expect_failures = [var.ssh_public_keys]
}

run "exposes_what_the_inventory_generator_reads" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = output.inventory_entry == { ip_address = "192.168.20.3", admin_username = "svcadmin" }
    error_message = "inventory_entry must carry the static address and the login user"
  }
}

run "carries_no_filter_unless_asked" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id = 203
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].firewall == false
    error_message = "a VM with no filter must keep the NIC's firewall off"
  }

  assert {
    condition     = length(proxmox_virtual_environment_firewall_ipset.ip_filter) == 0 && length(proxmox_virtual_environment_firewall_options.ip_filter) == 0
    error_message = "a VM with no filter must have no ipset and no firewall options"
  }

  assert {
    condition     = output.ip_filter_address == null
    error_message = "a VM with no filter must report none"
  }
}

run "holds_the_vm_to_its_own_address_when_filtered" {
  command = plan

  module {
    source = "./modules/proxmox_ubuntu_vm"
  }

  variables {
    vm_id     = 252
    ip_filter = true
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].firewall == true
    error_message = "the NIC's firewall must be on, or the node applies no filter to it"
  }

  assert {
    condition     = proxmox_virtual_environment_firewall_ipset.ip_filter[0].name == "ipfilter-net0" && proxmox_virtual_environment_firewall_ipset.ip_filter[0].vm_id == 252
    error_message = "the node's filter reads the set ipfilter-net0 of the VM's first NIC"
  }

  assert {
    condition     = length(proxmox_virtual_environment_firewall_ipset.ip_filter[0].cidr) == 1 && one(proxmox_virtual_environment_firewall_ipset.ip_filter[0].cidr).name == "192.168.25.2"
    error_message = "the set must hold the VM's own address and nothing else"
  }

  assert {
    condition = (
      proxmox_virtual_environment_firewall_options.ip_filter[0].enabled == true &&
      proxmox_virtual_environment_firewall_options.ip_filter[0].ipfilter == true &&
      proxmox_virtual_environment_firewall_options.ip_filter[0].input_policy == "ACCEPT" &&
      proxmox_virtual_environment_firewall_options.ip_filter[0].output_policy == "ACCEPT"
    )
    error_message = "the VM's firewall must be on with the filter and accept policies, so the filter is the only rule it adds"
  }

  assert {
    condition     = output.ip_filter_address == "192.168.25.2"
    error_message = "a filtered VM must report the address its filter holds"
  }
}
