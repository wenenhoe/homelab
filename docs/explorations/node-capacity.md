---
id: EXP-node-capacity
title: "Does the node have room for the hosts planned for it, and how is its headroom judged?"
type: exploration
status: open
summary: "Whether the always-on hosts, the on-demand Windows machine and the scratch runs fit on the one Proxmox node, and whether headroom is budgeted by configured memory, by measured use or by named run sets."
topic: deployment-platform
related: [ADR-0035, ADR-0053, ADR-0058, ADR-0092, ADR-0114, ADR-0116]
---

# Does the node have room for the hosts planned for it, and how is its headroom judged?

Several decisions add a VM to one Proxmox node and call its headroom limited: [ADR 0116](../decisions/0116-internet-egress-for-hosts-in-default-deny-zones/revision-000.md) adds two proxies, [ADR 0114](../decisions/0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md) the Gatehouse host, [ADR 0058](../decisions/0058-where-operator-work-runs/revision-000.md) the operator host, and the coding-agent host and the CD agent are planned too. The only accounting of the node is the early one in [ADR 0035](../decisions/0035-container-orchestration-platform/revision-000.md), taken before most of these existed. Each record sizes its own VM, and none asks whether the set fits.

## What bears on it

- **The node.** One Proxmox node with a 6-core i5-9400 (six physical cores, no hyperthreading), 32 GB of RAM (31 GiB reported) and 8 GiB of swap, with kernel same-page merging active. The repository declares no second node.
- **What is allocated now.** The guests that run today are allocated 26 GiB of the 31 GiB:

  | VM | Name | RAM (GiB) |
  | :-: | :--- | :-: |
  | 201 | OPNsense | 2 |
  | 202 | tailscale | 2 |
  | 203 | services | 2 |
  | 204 | play | 4 |
  | 205 | security | 2 |
  | 206 | storage | 4 |
  | 252 | operator-host | 2 |
  | 401 | Development | 8 |

  The stopped guests are 103, 104, 105, 402 and 403, each allocated 4 to 8 GiB, and the cloud-init template 106.
- **What changes in the plan.** VM 201 is rebuilt from the seed, and its size is set again then. VM 401 is replaced by the operator host and the CD agent. VM 402 is removed. VMs 403 and 103 to 105 may be managed by [`windows-vms.md`](../projects/windows-vms.md) later.
- **What is new.** The two proxies, the Gatehouse host, the operator host, the coding-agent host and the CD agent, plus the scratch gateways and test VMs a run creates. Only the CD agent has a size in its record, 2 to 4 GB. The operator host now runs at 2 GiB, the module's default. The sizes now being considered are 2 to 4 GiB for the Gatehouse host and about 2 GiB for each proxy, one or two of them. The coding-agent host is counted at 0: the maintainer expects not to run it on the node, which no decision records yet, and its 8 GiB when it is there. An earlier measurement had Squid holding about 45 MB resident on a 2 GB VM ([ADR 0053 revision 0](../decisions/0053-network-reach-of-the-coding-agent-host/revision-000.md)), so a proxy's memory is mostly the VM's floor, not the proxy.
- **The Windows machines.** VMs 103, 104 and 105 are templates and never run. VM 403 is allocated 8 GiB and runs on demand, as a gaming machine that plays on the `play` host's Minecraft server. Its GPU is attached by a PCI mapping, which pins its memory while it runs, so ballooning and same-page merging do not reclaim it.
- **The `security` host may shrink.** Monitoring is planned to move to an off-site host ([`off-site-monitoring.md`](../projects/off-site-monitoring.md)). VM 205 is allocated 2 GiB today, and its size would be set again once monitoring is out of it; how much it needs then is not known.
- **The reserve.** 2 to 4 GiB is kept free for the node itself.
- **A scratch run may need machines powered down.** A scratch gateway and its canary VMs are created on the same node as the always-on set, and whether they fit beside it, or only with some hosts stopped for the run, is not settled. A run that needs hosts stopped is a run set that excludes them, not headroom.
- **What the planned set adds up to, by allocation.** The always-on hosts that stay are VMs 201 to 206, 16 GiB, and the operator host, 2. VM 401 leaves, and the planned hosts add 2 to 4 for the CD forge, 2 to 4 for the Gatehouse host and 2 to 4 for the proxies, with the coding-agent host off the node: 24 to 30 GiB in all, less whatever `security` gives back. The node offers 31 GiB less the 2 to 4 GiB reserve, 27 to 29, so the set runs from 5 GiB of headroom to 3 over before VM 403 or a scratch run, and from 3 to 11 over with VM 403's 8 GiB. With the coding-agent host on the node, 8 more, it is 32 to 38, over by 3 to 11 before VM 403. It counts allocation, not use: a VM's configured memory is not what it holds, and the early accounting in ADR 0035 already relied on that.
- **CPU has the same shape and no measurement.** ADR 0035 counted 12 vCPU on five VMs over six cores already, and the VMs planned since add to that. Contention has not been measured.
- **Not examined here.** The disks: the NVMe holding the VM disks, the node's root file system and the backup drive.

## What the CD forge adds

The CD forge VM ([ADR 0044](../decisions/0044-prod-automation-trigger-and-execution/revision-000.md)) replaces the CD agent VM, so it takes that VM's place in the sums above. Its size is not recorded: [`cd-agent.md`](../projects/cd-agent.md) gives the agent's 2 to 4 GB and says the forge, a runner for each job identity (four AppRole jobs, and the management job of [ADR 0054](../decisions/0054-managing-an-untrusted-host-from-the-cd-agent/revision-000.md)) and disk for registry blobs are not measured. The rows below use 2 to 4 GiB as a floor, not as the VM's size.

| Row | GiB | Source | Configured or measured |
| :--- | :-: | :--- | :--- |
| Node, reported | 31 | this page, from the node | Measured |
| Reserve for the node | 2 to 4 | this page | Chosen, not measured |
| Offer (31 less the reserve) | 27 to 29 | derived | |
| VMs 201 to 206 | 16 | [`main.tf`](../../tofu/main.tf) (14 for 202 to 206) and [`opnsense-vm.md`](../topics/infra/tofu/opnsense-vm.md) (2 for 201) | Configured |
| VM 401 | 8 | this page; the VM is outside Tofu | Configured, as recorded |
| Operator host, VM 252 | 2 | [`operator_host.tf`](../../tofu/operator_host.tf) sets no size, so the module's default of 2048 MiB applies; the maintainer confirms it runs | Configured |
| Gatehouse host | 2 to 4 | this page, confirmed by the maintainer | Under consideration |
| Two proxies | 2 to 4 | this page; one or two, since the coding-agent host is not expected on the node. Squid held about 45 MB resident on a 2 GB VM | Under consideration; the 45 MB measured |
| Coding-agent host | 0 (8 if on the node) | the maintainer expects it off the node; no decision records that | Intent, not recorded |
| CD forge VM | 2 to 4 and more | [`cd-agent.md`](../projects/cd-agent.md) | The agent's figure; the forge, runners and blobs are not measured |

No measured figure of memory available on the node stands in the docs: the one this page held had no date or method and is dropped. Headroom is the offer less the allocation, so a negative figure is over:

| Set | Allocated | Headroom |
| :--- | :-: | :-: |
| Running today (201 to 206, 252, 401) | 26 | 1 to 3 |
| The same, with the forge VM at 2 to 4 | 28 to 30 | −3 to 1 |
| 401 retired, no forge | 18 | 9 to 11 |
| 401 retired, forge VM at 2 to 4 | 20 to 22 | 5 to 9 |
| Planned set, 401 retired, no CD VM, coding-agent host off the node | 22 to 26 | 1 to 7 |
| The same with the forge VM at 2 to 4 | 24 to 30 | −3 to 5 |
| That with 401 still running | 32 to 38 | −11 to −3 |
| The planned set with the coding-agent host on the node, 401 retired, forge VM at 2 to 4 | 32 to 38 | −11 to −3 |

The forge VM does not fit beside VM 401 by allocation at the top of the ranges and by at most 1 GiB at the bottom, so it waits for VM 401's retirement, as [`cd-agent.md`](../projects/cd-agent.md) says. After it, the planned set fits the offer only at the low end of the ranges, and with the forge VM it is over at the high end. Whether the coding-agent host is on the node moves the set by 8 GiB, far more than the forge does. Use under a job is not recorded: [`node-checks.md`](../topics/infra/node-checks.md#a-measured-memory-run) is the run that replaces the floor, and the minimum available it prints is the first measured figure for the table.

## Options

- **Budget by named run sets.** One table of what runs always, what runs on demand (the Windows machines) and what runs only during a scratch run, each with a memory ceiling, kept beside the VMID scheme in [`vm-provisioning.md`](../topics/infra/vm-provisioning.md). It answers the Windows question directly and costs a table to keep true.
- **Check configured memory in code.** A check sums the always-on VMs' memory from the Tofu inputs against a stated ceiling. It stops a VM that does not fit at review time, and it measures allocation, not use.
- **Budget by measured use.** Size each VM from what monitoring shows it using. It matches what the node really spends, and needs a window of history for hosts that do not exist yet.
- **Size each VM as it arrives.** What happens today. It has no point at which the set is added up.
- **Run the coding-agent host off the node.** It is the largest single item. The host would run on a cloud instance instead, which the set then needs no room for. It changes what the host's isolation rests on: the coding-agent zone is a VLAN of this node with a default-deny gateway, and a cloud instance has neither, so [ADR 0053](../decisions/0053-network-reach-of-the-coding-agent-host/revision-000.md)'s reach rules, the egress proxies and the access path would each need restating for it. [`coding-agent-host-placement.md`](coding-agent-host-placement.md) weighs it.
- **A second node.** Adds hardware, a cluster or a second state, and the repository declares one node. It is the answer only if the set does not fit under any of the above.

## Leaning

Budget by named run sets, with the always-on memory checked against a ceiling in code. The Windows question is answered: the templates are outside the budget and VM 403 is one on-demand set of 8 GiB. The sums above show the always-on set fits only narrowly without the coding-agent host on the node, and not with it, so the open choice is that host's placement more than how headroom is judged. Two facts still decide the sets: how far `security` shrinks once monitoring leaves it, and which hosts a scratch run needs stopped.
