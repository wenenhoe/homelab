# Egress proxy

How a host in a zone that denies direct Internet access reaches the few destinations it needs: through a filtering forward proxy in its own VLAN, the egress zone. [ADR 0116 (Egress for default-deny zones)](../../decisions/0116-internet-egress-for-hosts-in-default-deny-zones/revision-000.md) holds the reasoning. This page is what the repository builds of it.

```mermaid
flowchart LR
    subgraph V25["VLAN 25, management"]
        OP["Operator host"]
        CDA["CD agent (flow off)"]
    end
    subgraph V45["VLAN 45, egress"]
        PT["Trusted-tier proxy<br/>192.168.45.2"]
    end
    OP -->|"tcp 3128"| PT
    CDA -.->|"tcp 3128"| PT
    PT -->|"Internet only"| NET(["Internet"])
```

## The zone

VLAN 45 is the `egress` zone (`192.168.45.0/24`, VMIDs 450 to 499, interface `opt7` of the gateway's seed). The gateway's play writes it ([`opnsense-gateway.md`](tofu/opnsense-gateway.md#zones-and-interfaces)); it is never built by hand on the live gateway, since the play would remove a hand-built rule as drift.

| Direction | What the zone's rules allow |
| :--- | :--- |
| Into the zone | The operator hosts to the trusted-tier proxy's port (3128) and SSH, and the CD agent to its port. Nothing else: no other zone's host is admitted, and traffic inside the zone is switched on the bridge and never reaches the gateway |
| To the gateway | DNS, time and echo, as every zone with Internet has. The proxy resolves the names it is asked to tunnel through the gateway, since direct DNS to anything else is denied |
| Out of the zone | The Internet, and no private range: no other zone, the secrets store, the Proxmox node's management address or the rest of the WAN's network |

The trusted tier's proxy is VMID 452, so its address is `192.168.45.2` (`host_egress_trusted` in the play's hosts). The three flows to it are rows of the [zone policy](tofu/opnsense-gateway.md#zone-policy): [`operator-egress-proxy`](tofu/opnsense-gateway.md#zone-policy) and [`operator-egress-ssh`](tofu/opnsense-gateway.md#zone-policy) from the operator hosts, and [`cd-agent-egress-proxy`](tofu/opnsense-gateway.md#zone-policy), which is written but off until the CD agent runs ([notes](tofu/opnsense-gateway.md#flows-that-are-off)). The operator rules sit on the desktops and management interfaces: the operator host is in the desktops zone until the controller moves to its own VM in the management zone.

No other zone's rules reach the zone. The management zone still reaches the Internet directly (`management-wan` in the zone policy) until the operator host's allowlist exists.

## How the checks show it

[`flows.yaml`](../../../tools/network_checks/flows.yaml) carries the zone with its canary at `192.168.45.8` ([`network-boundary-checks.md`](network-boundary-checks.md#the-flows-in-the-list)): its gateway DNS, time and echo, its Internet, and a deny with a control for each flow it must not have, both ways between it and every other zone, to the secrets store, the Minecraft and KMS hosts and the node. The proxy address takes its port and SSH from the desktops canary, where the play lists it as an operator host, and every other zone's canary is refused, beside that control.

The [`egress-zone`](scratch-gateway-runs.md#the-egress-zone-run) scratch run tries them from a VM tagged 45. A scratch gateway has no proxy, so the run shows the zone and who may reach the proxy's address, not a proxy filtering a name.
