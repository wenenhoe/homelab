# Node checks

Two checks the maintainer runs by hand, because nothing in the repository can see the node or a second VLAN from outside: how much memory the node's guests use, and which source address `storage` sees for a connection from the management VLAN. Their results are not kept here: a measured state of the live node goes in the private drill record ([`data-classification.md`](../security/policy/data-classification.md)), and a change this page's procedure exposed is made here as a change to the procedure.

## A measured memory run

The node's accounting is by allocation (the open node-capacity exploration), and a VM's configured memory is not what it holds. The run samples what each guest's QEMU process holds in resident memory and what the node reports available, over a window in which a load runs, and prints each guest's peak beside its configured size.

Run it three times on the same guests, each with its own output directory: with the guests as they are, with a new VM idle, and with that VM under the heaviest thing it does. A VM's configured size is the figure `qm list` prints.

On the node, as root. The guests to watch are VMIDs of the [scheme](vm-provisioning.md#vmid--vlan--ip-scheme), and a VMID that has no running VM is skipped. Set the values, then start the sampler:

```sh
# the node, as root: paste alone
vmids="201 202 203 204 205 206 252 253 401"
secs=1800
interval=10
out=$(mktemp -d /root/memrun.XXXXXX)
echo "$out"
```

```sh
# the node, same shell: paste once the block above has run; it blocks for "secs" seconds
end=$((SECONDS + secs))
while [ "$SECONDS" -lt "$end" ]; do
  now=$(date +%s)
  avail=$(awk '/^MemAvailable:/ {print int($2/1024)}' /proc/meminfo)
  swap=$(awk '/^SwapTotal:/ {t=$2} /^SwapFree:/ {f=$2} END {print int((t-f)/1024)}' /proc/meminfo)
  ksm=$(cat /sys/kernel/mm/ksm/pages_sharing)
  echo "$now $avail $swap $ksm" >> "$out/node.log"
  for id in $vmids; do
    pid=$(cat "/var/run/qemu-server/$id.pid" 2>/dev/null) || continue
    rss=$(awk '/^VmRSS:/ {print int($2/1024)}' "/proc/$pid/status" 2>/dev/null) || continue
    echo "$now $id $rss" >> "$out/vm.log"
  done
  sleep "$interval"
done
```

While it runs, start the load from the VM under test, at a time inside the window: for the CD forge, one run of each job at once through the forge's scheduler, a push and a pull of the largest image the registry holds, and one backup run. Note the start and end times of each so the samples can be matched to them.

Read the result in the same shell, which prints each guest's peak resident memory in MiB, the lowest available memory and the highest swap use of the window:

```sh
# the node, same shell: paste after the sampler has ended
awk '!($2 in m) || $3 > m[$2] {m[$2]=$3} END {for (i in m) print "vm", i, "peak_rss_mib", m[i]}' "$out/vm.log" | sort -k2 -n
awk 'NR==1 || $2 < a {a=$2} $3 > s {s=$3} END {print "min_available_mib", a, "max_swap_used_mib", s}' "$out/node.log"
qm list
```

The peak is read against the guest's configured size and against the minimum available, which has to stay above the 2 to 4 GiB that node-capacity planning keeps free for the node. A guest's resident memory counts pages that same-page merging shares, and `ksm` in `node.log` is the number of pages shared, so the node's available figure is the one to size by. Remove the directory when the result is recorded:

```sh
# the node, same shell
rm -rf "$out"; unset out
```

## The source address `storage` sees

A key that [ADR 0075 (Job SSH identity)](../../decisions/0075-giving-an-automation-job-its-own-ssh-identity/revision-000.md) authorizes with `from=` is accepted only from the address `storage` sees. The management VLAN's gateway does not translate addresses between zones ([`opnsense-gateway.md`](tofu/opnsense-gateway.md): outbound NAT is automatic and only the WAN uses it), so the address should be the connecting host's own. The check reads it from `storage`'s side.

Run it from a host in VLAN 25 that holds a key `storage` accepts: the operator host (`192.168.25.2`, [`operator-host.md`](operator-host.md)) with the shared key, and the CD forge VM with its job's key once both exist. The gateway has to admit the host to port 22 of `storage`, which [`flows.yaml`](../../../tools/network_checks/flows.yaml) declares or does not. `storage`'s admin user is `storeadmin` ([`main.tf`](../../../tofu/main.tf)). Set the values:

```sh
# the host in VLAN 25: paste alone; it waits for storage's address or name
read -r -p 'storage: ' storage_host
```

```sh
# the same host: paste alone; it waits for this host's own address
read -r -p 'expected source address: ' expect
```

```sh
# the same host: paste once both answers are given
seen=$(ssh -o BatchMode=yes "storeadmin@$storage_host" 'printf %s "${SSH_CONNECTION%% *}"')
if [ "$seen" = "$expect" ]; then echo "ok $seen"; else echo "DIFFERENT: storage saw $seen"; fi
```

`SSH_CONNECTION` is set by `storage`'s `sshd` for the session, and its first field is the client address as `storage` sees it. A different address means something translates the connection, and the `from=` value of a job's key has to be that address instead.
