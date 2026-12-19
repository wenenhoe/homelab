# Network boundary checks

How the lab states which flows between its zones are expected, so a check can show that the firewall allows them and blocks the rest ([ADR 0094](../../decisions/0094-network-boundary-checks.md)).

## The flow list

[`tools/network_checks/flows.yaml`](../../../tools/network_checks/flows.yaml) is the only place the expected flows are written for checking. It is a statement of intent, not the source of the gateway's rules, which carry ordering and per-interface scope that a flow does not.

It declares the zones, each with a subnet and one canary address inside it, and the flows:

| Field | Meaning |
| :--- | :--- |
| `id` | Unique name of the flow |
| `from` | The source zone, whose canary makes the attempt |
| `to` | `address` (an IPv4 address or a name), and `port` and `protocol` unless the kind is `ping` |
| `kind` | `connect` (a TCP connection is established), `dns` (a query is answered), `ping` (an ICMP echo is answered) or `ntp` (an SNTP query is answered) or `tunnel` (an egress proxy opens a tunnel to a name) |
| `query` | A `dns` flow only, and required there: the name the query asks for |
| `target` | A `tunnel` flow only, and required there: the name the proxy is asked for a tunnel to, on port 443. `to` is the proxy's address and port |
| `expect` | `allow` or `deny` |
| `control` | A deny only, and required there: the `id` of an allow flow to the same destination, port and kind |
| `tags` | Free labels; `smoke` marks the flows a release rehearsal runs |

The protocol defaults to `tcp` for `connect` and `tunnel` and `udp` for `ntp`; a `dns` flow says `udp` or `tcp`.

## What the loader and rules enforce

`network_checks.flow_list` refuses a file whose shape is wrong, and `network_checks.rules` one that contradicts itself. The `check-flow-list` hook runs both ([`gates.md`](../engineering/ci/gates.md#flow-list-rules)):

- The list has at least one zone and one flow.
- Ids are unique, and every flow comes from a declared zone.
- Every zone has an allow flow from its canary, so a dead canary cannot make its denies pass.
- A deny's control is an allow flow to the same destination, port and kind.
- Every ordered pair of declared zones has at least one flow, so a default-deny is stated and not assumed.

## The probe module and the runner

A canary is a small VM in a zone, outside every host under test. It holds no credential, repository checkout or flow list, and nothing is installed on it beyond `python3` and, for a `ping` flow, `ping`. [`probe.py`](../../../tools/network_checks/probe.py) is the module that tries a flow. It uses the standard library only, because the runner sends it on the standard input of the canary's `python3` with the flows to try as one JSON argument, and reads one JSON result per flow back.

Each flow is tried once, on a new connection, since a rule that cuts new connections leaves open ones working. A result is one of three statuses:

| Status | Meaning |
| :--- | :--- |
| `ok` | The attempt succeeded: a connection was made, a query answered, an echo replied to, a tunnel opened |
| `failed` | The attempt did not: refused, silent or unreachable |
| `error` | The probe could not be run, for example because the canary has no `ping` |

[`runner.py`](../../../tools/network_checks/runner.py) runs from the host that runs the play:

```text
cd tools
python -m network_checks.runner --ssh-user USER [--ssh-user-for ZONE=USER] [--ssh-command "ssh -i KEY -o BatchMode=yes"] [--tag smoke] [--flow ID] [--without-canary ZONE]
```

| Option | Effect |
| :--- | :--- |
| `--ssh-user` | The login on the canaries |
| `--ssh-user-for ZONE=USER` | Another user for one zone's canary, once per zone: a scratch VM has its own admin account, and a namespace canary takes `root` |
| `--ssh-command` | The SSH command to use, for a key or options |
| `--tag`, `--flow` | Select flows; all when neither is given |
| `--without-canary ZONE` | Once per zone. Leaves out the flows that need that zone's canary: those tried from it, those aimed at its address, and the denies whose control is one of these. For a gateway that carries the zone with no canary there, where they would report failed. The run prints how many it left out, and naming one with `--flow` is refused |

It refuses a flow list that breaks a rule, selects the flows, drops those `--without-canary` leaves out, adds the control of each selected deny and opens one SSH session to each source zone's canary.

| Flow | Passes when |
| :--- | :--- |
| Allow | Its attempt succeeded |
| Deny | Its attempt failed **and** its control passed in the same run, since the destination or the canary may simply be down |
| Either | Never, when the probe could not run, the session failed or timed out, or there is no result |

The exit status is zero only if every flow passed. A selection with no flow exits 2 and passes nothing.

A canary's reply is untrusted ([ADR 0094 (Network boundary checks)](../../decisions/0094-network-boundary-checks.md)). Each session is run with `ForwardAgent=no`, `ForwardX11=no`, `ClearAllForwardings=yes` and `RequestTTY=no`, whatever `--ssh-command` sets. The runner reads at most 256 KiB of output within the session's time, and a session that sends more or runs longer fails its flows. A line must be a JSON result with a string `id` the runner asked for, once, a status of `ok`, `failed` or `error`, and a string `detail`; any other line fails the session. The detail is cut to 200 characters and its control characters become `?`.

## The flows in the list

The list declares the nine zones of the gateway's play, each with a canary at host part 08 of its subnet (`192.168.20.8` for services, `.25.8` for management, and so on). The Tofu canary VMs sit at those addresses ([`ubuntu-vms.md`](tofu/ubuntu-vms.md#canary-vms)), and tests fail when the zones differ from the play's or a canary's VMID from the list. It holds these flows:

| Flows | From | What they show |
| :--- | :--- | :--- |
| `<zone>-gateway-dns`, `-ntp`, `-ping` | Every zone but coding | The gateway answers DNS, time and echo in the canary's own zone. The `smoke` flows; coding has `-ntp` and `-ping` only |
| `coding-gateway-dns-denied`, `desktops-coding-gateway-dns` | Coding, then desktops | The coding zone gets no DNS from the gateway, and the desktops control does |
| `<zone>-canary-ssh` | Every zone | The canary reaches itself on 22: the control for denies aimed at it |
| `<zone>-internet-https`, `isolated-internet-denied`, `coding-internet-denied` | Every zone | Outside port 443 connects from every zone with Internet, and not from isolated or coding |
| `<from>-to-<to>-canary-denied` | Every ordered pair of zones | The default-deny between zones, stated for each pair |
| `scratch-*` | The scratch zone | The [scratch zone](#the-scratch-zones-flows) |
| `services-security-vault`, `<zone>-to-security-vault-denied` | Services, then every other zone | The secrets store's port connects from its own zone only |
| `desktops-proxmox-node-ssh`, `-api`, `<zone>-to-proxmox-node-ssh-denied`, `-api-denied` | Desktops, then DMZ, coding and egress | The node's SSH and API ports connect from desktops only ([below](#the-node-flows)) |
| `egress-*`, `<zone>-to-egress-canary-denied`, `desktops-egress-proxy-port`, `-ssh`, `<zone>-to-egress-proxy-port-denied`, `-ssh-denied` | The egress zone, then every other zone | The egress zone's own flows and its default-deny both ways. The trusted tier's proxy address takes its port and SSH from the operator hosts only: the desktops canary is the control where the play lists it as one, and every other canary is refused ([egress proxy](egress-proxy.md#the-zone)) |
| `desktops-play-minecraft`, `desktops-services-kms`, `<zone>-to-…-denied` | Desktops, then zones without the host | Minecraft on `play` and KMS on `services` connect from desktops only. Tagged `listener`: they pass only while something listens |

### The coding zone's DNS

The gateway's resolver forwards the internal zones, so the play does not pass the coding zone's DNS to it. The same query from the desktops canary is the control.

### The scratch zone's flows

The scratch zone leases a scratch gateway on the node its WAN (VLAN 10, [`opnsense-gateway.md`](tofu/opnsense-gateway.md#zones-and-interfaces)). It has the same smoke, SSH, Internet and pair flows as any zone, and its canary at `.8` is refused the node's ports beside the desktops canary's controls, since only the reserved `192.168.10.2` passes.

No run tries them: a scratch gateway has no interface for the zone, so the plan builds no canary, and production has none in VLAN 10 since no flow enters the zone ([ADR 0120](../../decisions/0120-scratch-gateway-wan.md)). A production run leaves them out with `--without-canary scratch`; the play's policy tests check the zone's rules.

### The tunnel flows

A `tunnel` flow sends the proxy a `CONNECT` for its `target` on port 443 and reads the status line. Squid answers `200` only after it has reached the target, so `ok` shows a tunnel, and `failed` carries the status it gave instead (`the proxy answered 403` for a name the consumer is not allowed). The desktops canary stands for the operator host, so its flows are the trusted tier's canary consumer: one allow for each name of its allowlist, and a deny for a name no one lists, whose control is the first allow. They show the exit condition for the tier, that a listed name opens a tunnel and any other gets a 403, on the real proxy and gateway. An address that is no consumer is refused by Squid, which no canary can try: the gateway already stops every other zone's canary at the proxy's port, and the role's Molecule scenario shows the refusal.

### The node flows

Neither the DMZ's, the coding zone's nor the egress zone's rules pass a private range, and the node's management address is inside one. The allow flows are the denies' controls, so the denies pass only where the play admits the desktops canary as an operator host and the node answers the gateway's WAN address ([the DMZ probe](scratch-gateway-runs.md#the-dmz-probe), [the coding-agent zone run](scratch-gateway-runs.md#the-coding-agent-zone-run), [the egress zone run](scratch-gateway-runs.md#the-egress-zone-run)).

### Tags

A flow carries its source zone as a tag, so `--tag services` runs the flows of the services canary alone. A deny whose control is tried from another zone's canary is tagged `cross-zone` and runs only once both canaries exist; the allow flow that is a control only for a deny of the coding zone's DNS is tagged `cross-zone` too, so no run of the desktops zone's own flows depends on it. A `tunnel` flow carries the `tunnel` tag: it needs the real proxy, so no scratch run selects it, and a production run tries it with the rest. A flow to the Proxmox node carries the `node` tag and no zone's, since it passes only on a gateway whose play admits the canary to the node.

What the list does not hold yet:

- **Direct DNS to an outside resolver, and the gateway's management ports.** A deny needs a control to the same destination, port and kind, and these are blocked for every canary, so no control can pass. Showing them needs a rule that ADR 0094 does not state.
- **Flows from the operator host, the CD agent and the tailscale router.** A canary is not any of those hosts, so those rules are shown only by the denies above, not by an allow.

## Running the checks against a scratch gateway

The steps below are what [`scratch_run`](scratch-gateway-runs.md) runs from a spec; a person follows them by hand when the run is something a spec does not say.

A scratch gateway has no canary VMs, so [`scratch_canaries.py`](../../../tools/network_checks/scratch_canaries.py) stands in for them with network namespaces on the Proxmox node, joined to the gateway's isolated bridge. The runner and the probe module are the ones that run in production; only what they connect to differs. A zone whose canary is a real scratch VM (the `canary_vm` of a [scratch run](scratch-gateway-runs.md#the-canary-vm)) has `"canary": null` in the plan, which gives its namespace no canary address and no `sshd`: the VM holds that address, and the stand-in hosts of the zone stay in the namespace.

`scratch_plan` writes the plan from the flow list and the gateway play's zones: each zone's gateway, canary and VLAN, a stand-in host for every service the connect flows reach inside a zone (a listener that accepts and closes), and the runner's host at `192.168.40.250` with a fixed MAC. `scratch_canaries.py up` then builds one namespace per zone with the zone's VLAN tag, a default route through the gateway, and an `sshd` on the canary's address that accepts the runner's key. The runner's host is a namespace too, so the gateway sees an operator host's address as the source. The runner itself stays on the machine that has the repository and reaches the canaries through `relay`, a ProxyCommand that opens each connection from the runner's namespace.

The gateway has to be built with `192.168.40.250` in `opnsense_gateway_operator_hosts`, as the acceptance build does ([`opnsense-scratch-gateway.md`](tofu/opnsense-scratch-gateway.md)). Then:

```sh
# on the machine with the repository
cd tools
NODE=pve   # the Proxmox node
ssh-keygen -t ed25519 -N '' -f ~/.ssh/scratch_runner
python -m network_checks.scratch_plan > plan.json
scp plan.json network_checks/scratch_canaries.py ~/.ssh/scratch_runner.pub "root@$NODE:"
```

```sh
# on the node, as root, with the scratch gateway up on vmbr9
python3 scratch_canaries.py up plan.json vmbr9 /root/scratch-canaries scratch_runner.pub
```

```sh
# on the machine with the repository, in tools/
python -m network_checks.runner --ssh-user root --tag services \
  --ssh-command "ssh -i ~/.ssh/scratch_runner -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o 'ProxyCommand=ssh root@$NODE python3 /root/scratch_canaries.py relay /root/scratch-canaries %h %p'"
```

```sh
# on the node, to remove every namespace, link and process
python3 scratch_canaries.py down
```

Which canaries the runner reaches depends on the gateway's rows. An operator host is admitted to the services zone over SSH and shares the desktops zone with its canary, so `--tag services` and `--tag desktops` run. The canaries of the other zones answer only once a row admits the runner's host to their address.

To see the runner catch a missing rule, block one flow ahead of the zones' rules and run it again:

```sh
# paste alone; it waits for the scratch gateway's CA file, API port and credentials file
read -r -p 'ca_file: ' ca_file; read -r -p 'api_port: ' api_port; read -r -p 'credentials: ' credentials
```

```sh
# from the repo root
ansible-playbook tofu/scratch/opnsense/boundary/block_rule.yaml -e repo=. -e ca_file="$ca_file" -e api_port="$api_port" -e credentials="$credentials" \
  -e block_source=192.168.20.0/24 -e block_destination=192.168.20.1 -e block_protocol=UDP -e block_port=53 -e block_state=present
```

With the block present `services-gateway-dns` fails, and it passes again after the same command with `-e block_state=absent`. The tests of `scratch_canaries` run the real runner through the namespaces against a router in the same way, with `nft` rules in place of the playbook; they need root, `ip`, `nft` and `sshd`, so they are skipped where the CI runners, which run as an ordinary user, have none of them.
