# Egress proxy

How a host in a zone that denies direct Internet access reaches the few destinations it needs: through a filtering forward proxy in its own VLAN, the egress zone. [ADR 0116 (Egress for default-deny zones)](../../decisions/0116-egress-for-default-deny-zones.md) holds the reasoning. This page is what the repository builds of it.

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

[`flows.yaml`](../../../tools/network_checks/flows.yaml) carries the zone with its canary at `192.168.45.8` ([`network-boundary-checks.md`](network-boundary-checks.md#the-flows-in-the-list)): its gateway DNS, time and echo, its Internet, and a deny with a control for each flow it must not have, both ways between it and every other zone, to the secrets store, the Minecraft and KMS hosts and the node. The proxy address takes its port and SSH from the desktops canary, where the play lists it as an operator host, and every other zone's canary is refused, beside that control. Three `tunnel` flows from the desktops canary try the proxy itself: a tunnel to each of the canary consumer's two names, and a refusal of a name it does not list ([`network-boundary-checks.md`](network-boundary-checks.md#the-tunnel-flows)).

The [`egress-zone`](scratch-gateway-runs.md#the-egress-zone-run) scratch run tries them from a VM tagged 45. A scratch gateway has no proxy, so the run shows the zone and who may reach the proxy's address, not a proxy filtering a name.

## The proxy

The trusted tier's proxy is VM 452 (`egress-trusted`, 2 cores, 2 GiB, a 16 GiB disk), declared in [`tofu/egress_proxy.tf`](../../../tofu/egress_proxy.tf) and built from the same template as the other Ubuntu VMs ([`ubuntu-vms.md`](tofu/ubuntu-vms.md)). Its address and login user come from the generated inventory, and the host is in the inventory's `egress_proxy` group and so patched by `maintenance.yaml` like any other host. The [`egress_proxy`](../../../ansible/roles/egress_proxy) role configures it, applied from the operator host by `playbooks/egress-proxy.yaml` over SSH.

The role installs Squid from the Ubuntu archive and writes a configuration that:

- listens on the VM's own IPv4 address and port 3128, and on nothing else;
- admits a consumer by the address it sends from, to the names of its own allowlist: a `CONNECT` to port 443, or a plain request to port 80, for a name the allowlist lists. Squid compares the requested host name only, so a name matches exactly, and a name with a leading dot also matches every name under it;
- answers every other request with a `403`, so a host that is no consumer, or has no allowlist, reaches nothing;
- caches nothing, adds no `Via` header and passes no client address on.

Squid starts as root and drops to its own user. The unit's drop-in keeps no new privileges, a read-only system, no home directories or device nodes, IPv4 and Unix sockets only, and four capabilities: `CAP_SETUID` and `CAP_SETGID` for the hand-off, `CAP_CHOWN` and `CAP_DAC_OVERRIDE` for its log and spool directories.

### The address filter

An allowlist is keyed by the address a consumer sends from, and a host sharing its VLAN could send as that address. A consumer VM therefore carries the node's per-VM IP filter with its own address, so the node drops what it sends from another ([`ubuntu-vms.md`](tofu/ubuntu-vms.md#the-address-filter)). The operator host carries it. The CD agent's VM carries it as its own project builds it, and the proxies listen on IPv4 only, the family the filter covers.

### The allowlists

The one source is [`group_vars/egress_proxy.yaml`](../../../ansible/inventory/group_vars/egress_proxy.yaml): `egress_consumers`, each with a name, a tier (`trusted` or `untrusted`) and the address it sends from, and `egress_allowlists`, one list of names for each consumer. The role takes the tier from the host's `egress_proxy_tier` and renders only the consumers of that tier, so a name listed for one tier's consumer is in no configuration of the other. The same role configures either tier.

Before it changes anything the role checks the source with [`egress_proxy_errors`](../../../ansible/filter_plugins/egress_proxy.py): every consumer has a distinct name and address and a non-empty allowlist, every allowlist has a consumer, every name is a lower-case host name or a domain with a leading dot, and the tier is one of the two. [`test_egress_allowlists.py`](../../../ansible/tests/test_egress_allowlists.py) runs the filter and the template against the repository's source and against copies with one thing wrong: a consumer with no allowlist, an allowlist with no consumer, two consumers at one address, a name that could start a directive, and a tier's configuration that holds a name or address of the other tier.

A consumer's project adds its own entry and allowlist. The source holds the canary today: it stands for the operator host while that host runs in the desktops zone, at the desktops canary's address, with the two hosts `uv.lock` names for the Python package index and its files.

### What the role's scenario shows

The `default` scenario of the role runs a real Squid under systemd and checks, beside a control for each, that:

- a consumer reaches a name of its own allowlist by a tunnel and by a plain request, and is refused a name no one lists, a name only a neighbour of its tier lists and a name only the other tier lists;
- an address that is no consumer is refused even a name every consumer lists;
- a name under a dotted domain is reached;
- the other tier's consumer, address and names are in no directive, and the last rule denies all;
- Squid listens on its own address and no wildcard, its unit holds the sandbox above and a worker runs as the unprivileged user.

A second converge changes nothing. The scenario's origins are local listeners, with the test names mapped to loopback, so it needs no Internet.

## Trying the tunnel flows on the live proxy

The tunnel flows come from the desktops canary, VM 408 at `192.168.40.8` ([`ubuntu-vms.md`](tofu/ubuntu-vms.md#canary-vms)), which the source lists as the canary consumer. The gateway admits a host to the proxy's port only as an operator host, and a canary holds no credential, so the canary is an operator host for the run alone: a run lists it, and the next apply of the play removes it.

```sh
# operator host: the play's variables with the canary added
jq '.opnsense_gateway_operator_hosts += ["192.168.40.8"]' "$HOME/.opnsense-play-vars.json" > "$HOME/.opnsense-play-vars-canary.json"
```

```sh
# operator host, in ansible/: apply the play with the canary listed
PLAY="-e opnsense_gateway_ca_file=$HOME/opnsense-firstboot/gateway-cert.pem -e @$HOME/.opnsense-play-vars-canary.json"
ansible-playbook playbooks/opnsense.yaml --check --diff $PLAY
ansible-playbook playbooks/opnsense.yaml --diff $PLAY
```

```sh
# operator host: paste alone; it waits for the path of the runner's private key
read -r -p 'runner key: ' runner_key
```

```sh
# operator host, in tools/: the three tunnel flows and the control of the deny
python -m network_checks.runner --ssh-user canary --ssh-command "ssh -i $runner_key -o BatchMode=yes" --tag tunnel
```

```sh
# operator host, in ansible/: apply the play without the canary, which removes its rows, and check that nothing is left
PLAY="-e opnsense_gateway_ca_file=$HOME/opnsense-firstboot/gateway-cert.pem -e @$HOME/.opnsense-play-vars.json"
ansible-playbook playbooks/opnsense.yaml --diff $PLAY
ansible-playbook playbooks/opnsense.yaml --check --diff $PLAY
rm -f "$HOME/.opnsense-play-vars-canary.json"
```

A pass shows a tunnel to each name of the allowlist and a 403 for a name no one lists. The second apply must change only the canary's rows, and the `--check` after it must report no change.

## When the proxy is down

A `tofu apply` from the operator host reaches the state bucket through the proxy, so a proxy that is down blocks the run that would rebuild it. The gateway's play has a temporary rule for that case: while `opnsense_gateway_bypass` is true, the operator hosts reach `opnsense_gateway_bypass_endpoints` directly on port 443 from the management zone. The endpoints are the state bucket's and its copy's storage hosts and the providers' registries; they depend on the account, so they are not in the repository and the play stops without them. Each must be one host name or IPv4 address: a network or a wildcard is refused, since it would widen the rule.

The play owns the rule. It is present while the variable is true and declared absent otherwise, so a rule left in place after the variable is unset is reported by the next `--check` as a changed task named for the rule, with no further step to find it ([`opnsense-gateway.md`](tofu/opnsense-gateway.md#variables-the-play-needs)). The rule changes nothing while the management zone still reaches the Internet directly, since `management-wan` passes everything but the private ranges; it matters once that flow is narrowed to the proxy's allowlist.

To apply it, the operator host runs the play from the operator host's own address to the gateway, which it reaches without the proxy. Each step is its own block:

```sh
# operator host: paste alone; it waits for the state bucket's storage host
read -r -p 'state bucket host: ' bucket_host
```

```sh
# operator host: paste alone; it waits for the state copy's storage host
read -r -p 'state copy host: ' copy_host
```

```sh
# operator host: paste alone; it waits for the provider registry's host
read -r -p 'provider registry host: ' registry_host
```

```sh
# operator host: the play's variables with the rule switched on
umask 077
jq --arg a "$bucket_host" --arg b "$copy_host" --arg c "$registry_host" '. + {opnsense_gateway_bypass: true, opnsense_gateway_bypass_endpoints: [$a, $b, $c]}' \
  "$HOME/.opnsense-play-vars.json" > "$HOME/.opnsense-play-vars-bypass.json"
```

```sh
# operator host, in ansible/: dry run, then apply, with the rule on
PLAY="-e opnsense_gateway_ca_file=$HOME/opnsense-firstboot/gateway-cert.pem -e @$HOME/.opnsense-play-vars-bypass.json"
ansible-playbook playbooks/opnsense.yaml --check --diff $PLAY
ansible-playbook playbooks/opnsense.yaml --diff $PLAY
```

Once the proxy is rebuilt, apply the play with the ordinary variables, which removes the rule and its alias, then check that nothing is left:

```sh
# operator host, in ansible/: the rule off
PLAY="-e opnsense_gateway_ca_file=$HOME/opnsense-firstboot/gateway-cert.pem -e @$HOME/.opnsense-play-vars.json"
ansible-playbook playbooks/opnsense.yaml --diff $PLAY
ansible-playbook playbooks/opnsense.yaml --check --diff $PLAY
rm -f "$HOME/.opnsense-play-vars-bypass.json"
```

The second run must report no change. The path is rehearsed on the cadence of [ADR 0101](../../decisions/0101-dr-exercise-cadence.md), with the result kept as that record says.
