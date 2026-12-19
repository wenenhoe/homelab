---
id: EXP-coding-agent-host-placement
title: "Where should the coding-agent host run: on the node, or on a cloud instance?"
type: exploration
status: open
summary: "Whether the coding-agent host stays a VM in its own VLAN on the one Proxmox node or runs on demand on a cloud instance, and what that changes for its egress, management and access."
topic: security-hardening
related: [ADR-0045, ADR-0050, ADR-0051, ADR-0053, ADR-0054, ADR-0055, ADR-0116]
---

# Where should the coding-agent host run: on the node, or on a cloud instance?

The coding-agent host is planned as a VM in VLAN 30 on the Proxmox node
([ADR 0051](../decisions/0051-coding-agent-execution-isolation/revision-000.md),
[ADR 0053](../decisions/0053-network-reach-of-the-coding-agent-host/revision-000.md)).
It is the largest single host the node would take on
([`node-capacity.md`](node-capacity.md)), and a cloud instance could host it
instead. Its isolation, egress, management and access each rest on where it
runs, so the placement is decided before the stages that build it.

## What bears on it

- **What is built.** Only the first stage of the zone project is under way, which
  carries VLAN 30 in the gateway's play. Applying the zone to the production
  gateway, the host, its role, its egress path, its lifecycle and its access path
  have not started.
- **Why it is asked now.** The maintainer's coding-agent work runs in the
  provider's cloud sessions today, so nothing is waiting on a host. An own host
  is the answer to a later case: sessions that are metered, limited or withdrawn,
  so that the work has to run on hardware or an instance the lab pays for. The
  question is therefore how to be ready for that case at the least cost, and the
  stages that build the host can wait for it.
- **An own host is not the only place.**
  [ADR 0122](../decisions/0122-where-coding-agent-work-is-built-and-tried/revision-000.md)
  lets the provider's cloud sessions do this work too, and keeps an own host as
  the fallback. This question is about that host.
- **It already runs on demand.** [ADR 0054](../decisions/0054-managing-an-untrusted-host-from-the-cd-agent/revision-000.md)
  starts it when the maintainer wants the agent and rebuilds it from its Tofu
  definition each time, so it need not exist between sessions. That fits an
  instance created for a session, and it does not need an always-on cloud host.
- **Isolation.** ADR 0051 rests on a dedicated VM, without nested virtualization,
  on a hypervisor shared with the rest of the lab. A cloud instance shares none of
  that hypervisor and sits in another provider's account.
- **Egress.** The coding-agent zone reaches the Internet only through the
  untrusted-tier proxy of [ADR 0116](../decisions/0116-internet-egress-for-hosts-in-default-deny-zones/revision-000.md),
  which filters by destination name. A cloud network filters by address, so a
  host there still needs a filtering proxy beside it. The untrusted-tier proxy
  also serves the DMZ, so it cannot leave with the coding-agent host unless the
  DMZ's consumer leaves too. A proxy idled at about 45 MB resident on a 2 GB VM
  in an earlier measurement, so one beside the host would need little.
- **Management.** The CD agent converges the host over SSH from a job that holds
  only the host's key. Building the host on a cloud provider adds a provider
  credential to whatever creates it, which is the subject of
  [`cloud-credential-custody.md`](cloud-credential-custody.md).
- **Access.** The maintainer's laptop reaches the host over a route that only
  the laptop is granted. A cloud instance joins the tailnet as a node with a
  tag, and the grant is written against the tag.
- **Access without a shell.** The maintainer reaches the host over SSH with
  the key of ADR 0055. If Claude Code's remote control lets the maintainer
  drive a session on the host from the web or desktop app, the host connects
  outward and needs no inbound path and no such key. It would then hold a
  Claude login or token that the agent can read, and anyone who controls that
  account would control a session on the host. Whether remote control works
  against a self-hosted host, what credential it leaves there, and how a
  series leaves it (a cloud session sends a file to the user; a remote
  control session may not) were tried; see "What the trials showed".
- **What leaves the host.** A series is the only thing that has to. ADR 0050
  keeps a credential that can write to GitHub off the host, and
  `deliver_series` runs only where `CLAUDE_CODE_REMOTE` is `true`, which
  describes a machine that is thrown away. A host built for each session fits
  that, and [ADR 0056 (Workstation credentials)](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md)
  uses the same shape for the host that lands a change when Gatehouse is down.
- **The proxy beside the agent.** ADR 0053 keeps the allowlist on a VM the
  agent cannot reach. A proxy on the same VM, run as another user, can be made
  the agent's only way out with `nftables` rules that match the owning user,
  since an environment variable the agent can unset is not enough. It holds
  only until the agent becomes root or joins a group that is root in effect:
  membership of the `docker` group is, and Molecule needs a container runtime,
  which ADR 0051 leaves open, so rootless containers would be needed. Claude
  Code's sandbox filters by domain through a proxy outside the sandbox and
  can take its settings from a root-owned file the agent cannot edit, which
  protects the commands it runs and not the Claude process itself. The path of
  that file was checked and its precedence over a user file was not; see
  "What the trials showed". What a bypass would leak from
  a host that holds no credential and a public repository is the Claude token,
  so a short-lived or narrowly scoped one would shrink the loss.
- **The cloud allowance.** Oracle's documented Always Free Ampere allowance is
  pooled hours per month, not a cap on what runs at once: 3,000 OCPU-hours and
  18,000 GB-hours a month is 4 OCPU and 24 GB running all month, and 1,500 and
  9,000 is 2 OCPU and 12 GB. It was cut from the first to the second on 15 June
  2026, and instances over the new limit were later reported disabled. The
  [Always Free resources page](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm),
  read again, now says "All tenancies get the first 1,500 OCPU hours and 9,000
  GB hours per month" for the A1 shape, equal to 2 OCPUs and 12 GB, and that
  Oracle "will only charge you for resource usage above the Always Free limits"
  after an upgrade. It does not say whether a pay-as-you-go account keeps the
  earlier, larger quantity, and the pay-as-you-go price page, which in an
  earlier reading still gave 3,000 and 18,000, was not read again. The account
  here is pay-as-you-go, and Oracle support is reported to have said that such
  accounts keep the larger allowance. That is not published policy. What the
  account's usage page shows for its monthly free quantity still has to be read
  before anything relies on it.
- **What a billed hour costs.** Oracle's compute price list gives Ampere A1 at
  $0.01 per OCPU-hour and $0.0015 per GB-hour. A host of 2 OCPU and 8 GB is
  then $0.032 an hour, so a session of a few hours costs cents and 100 hours in
  a month about $3, before the boot volume. Read the rates again on the price
  list when the choice is made. The allowance therefore decides little about the
  cost of this host; it matters for Wazuh, which runs all month.
- **Who else wants it.** The security-event pipeline of
  [ADR 0045](../decisions/0045-security-event-collection-and-alerting/revision-000.md)
  plans the same allowance for Wazuh, at a size now being considered of 2 OCPU
  and 8 GB. Wazuh's documented minimum for a single-node stack is 4 cores and
  8 GB, so 2 OCPU is half the cores. ADR 0045 holds whether it is adequate as an
  open assumption with a spike, and for the monitored set this question adds
  nothing to it. Its images on Arm64 are a second check that record names.
- **The sums.** Wazuh at 2 OCPU and 8 GB all month, and the host at 2 OCPU and
  8 GB while it is up, is 4 OCPU and 16 GB at once. Against the larger allowance
  that fits in a pool of 3,000 OCPU-hours even if the host ran all month (about
  1,460 hours for Wazuh, leaving about 1,540, or 770 hours of the host). Against
  the smaller allowance it is over by 2 OCPU and 4 GB while the host is up, and
  the OCPU pool is the one that runs out, with about 40 hours left after Wazuh
  and so about 20 hours of the host before billing.
- **Architecture.** Ampere is Arm64. The role, the sandbox and Claude Code on
  Arm64 are not tested here. Claude Code's
  [sandbox documentation](https://code.claude.com/docs/en/sandboxing) names no
  architecture limit: on Linux it needs `bubblewrap` and `socat`, the seccomp
  filter that blocks Unix sockets is optional, and on Ubuntu 24.04 and later an
  AppArmor profile for `bwrap` is needed first. When the sandbox cannot start,
  Claude Code runs commands unsandboxed unless `sandbox.failIfUnavailable` is
  `true`, so the host's settings have to set it. The
  [sandbox runtime](https://github.com/anthropic-experimental/sandbox-runtime)
  documents the seccomp filter for x64 and arm64 in one place and ships
  pre-generated filters for "x86-64 and arm" in another, so whether arm64 needs a
  local build is still to be checked on an Arm instance. The other free
  instances are too small: Oracle's AMD micro instances are 1 GB, and Google's
  free instance is 1 GB with 1 GB of free outbound transfer a month.
- **Capacity to create.** An instance created for each session needs the region
  to have Ampere capacity at that time. Oracle's community forum has recent
  reports of "out of host capacity" for the A1 shape in several regions, some
  lasting weeks, including one from a user who deleted an instance and could not
  recreate it. Whether the account's home region is one of them has not been
  looked at, and Ampere availability can only be tested by trying to create the
  instance there. A host that is stopped and restarted may have the same
  problem, and stopped instances over the new limit were reported unable to
  start. Oracle's own pages say the same in milder words: the
  [shapes page](https://docs.oracle.com/iaas/Content/Compute/References/computeshapes.htm)
  says "Capacity might be limited for A1 shapes", and the Always Free page
  describes "out of host capacity" as a temporary lack of Always Free shapes in
  the home region, to be met by another availability domain, waiting, or
  upgrading to a paid account, "which gives you access to more types of Compute
  resources". Whether a paid account sees capacity more often is not stated.
- **Not examined here.** Moving other hosts off the node, such as the apps of
  `services` that could sit in a DMZ. That is a separate question with its own
  options.

## Options

- **Stay on the node.** What the projects plan. It keeps one provider, one
  firewall and one set of flows, and it takes 8 GiB of a node that the planned set
  already exceeds, and it leaves the host sharing a hypervisor with the lab.
- **A cloud instance created for each session.** The instance is built from its
  Tofu definition at each start and destroyed after, with a filtering proxy
  beside it. It takes nothing from the node and sits behind another provider's
  boundary. It costs a provider credential in the creating job, a second place
  that holds the egress rules, and a dependency on capacity at the moment of
  creation.
- **A cloud instance that is stopped between sessions.** Keeps the disk and
  avoids rebuilding, which ADR 0054 chose against, and costs the boot volume's
  share of the allowance.
- **A host built for each session, on the node or in the cloud, reached by
  remote control, with the proxy on the same VM as another user.** It drops the
  access key and the second VM for the proxy. It rests on remote control working
  there, on a Claude credential on an untrusted host, on the agent never
  getting root, and on a cloud network that filters by address only, which is
  why the proxy has to be in the instance. On the node it still takes the
  memory this question started from.
- **One instance won once and kept.** Creation is attempted until it succeeds,
  and the instance is then held, so capacity is needed once and not for each
  session, and a fresh workspace per session is a user or a rootless container
  on it. It needs the instance to stay busy enough not to be reclaimed, and it
  bills for what exceeds the allowance. Running a hypervisor on it to create
  virtual machines is not shown to work: whether the A1 shape offers nested
  virtualization and whether Proxmox VE supports Arm64 were not established.
- **A small paid instance outside any free allowance.** Avoids the allowance and
  the Wazuh competition for it, at a monthly cost and the same Arm64 and
  credential questions if it is Arm.

## What the trials showed

The maintainer ran these on an emulated arm64 guest (Ubuntu 24.04, Claude Code
2.1.352 for `linux-arm64`), because no Ampere capacity could be had. Emulation
shows what runs on the architecture, not how fast. Capacity was not shown by it.

- **Arm64 sandbox.** `bwrap` runs, the dependency check passes, and Claude Code
  installs and signs in with the documented installer. On Ubuntu 24.04 the
  kernel setting that restricts unprivileged user namespaces is on, so the
  AppArmor profile for `bwrap` is what lets the sandbox start.
- **A root-owned settings file.** Claude Code read
  `/etc/claude-code/managed-settings.json`, and the agent's account could not
  write it, move it, or add a file beside it. Whether it outranks a conflicting
  value in the agent's own settings was not tested.
- **Remote control.** `claude remote-control` ran on the guest, appeared in the
  provider's web app, and answered prompts sent from there. It opens no listener
  beyond one on loopback owned by the Claude process, and it kept its session
  for longer than the three minutes the documentation gives for a refused
  connection while it reached the provider only through a proxy that allowed a
  single host, `api.anthropic.com`. Refusals of telemetry and connector hosts did
  not end it.
- **What it leaves on the host.** The login is a credential file in the agent's
  home, readable by the agent's user. From the agent's sandboxed shell an open
  of that file was refused, while `test -r` said it was readable, so a
  permission check is no evidence. A file outside the project and its decoy
  token could be read through the file tool after a permission prompt, so the
  prompt was the only gate. Whether the file tool reads the credential file was
  not tested. Remote control also synced the account's skills and plugins into
  the agent's home, including executable scripts, so the account's own skill
  set is part of what the host runs.
- **How a series leaves.** A file written in the session was offered as a
  download in the web app, and so was one named `.series`. `CLAUDE_CODE_REMOTE`
  was not set in the session, so `deliver_series` would refuse to run there
  until the host sets it on purpose.
- **A same-VM proxy under another user.** With `nftables` dropping every packet
  the agent's user sends except on loopback, a forwarder under another user was
  the agent's only way out: direct connections and IPv6 were refused, and
  unsetting the proxy variables did not help. The agent could still resolve
  names through the local resolver. An account in the `docker` group reached
  the network anyway, since the daemon makes the connection as root, so the rule
  covers an agent without root-equivalent access and a container runtime needs
  one that is rootless.
- **What a name allowlist cannot tell.** `api.anthropic.com` is one name for
  every account, so allowing it leaves a path to any account's API, the
  attacker's own included. This holds for a proxy on the node as much as for one
  in the cloud.
- **Capacity.** Over about 17 hours the account's home region, which has one
  availability domain, refused all 26 attempts to create an Ampere instance
  with "out of host capacity", at every hour of the day. Two of them were manual
  and asked for 2 OCPU and 8 GB, and one asked for 1 OCPU and 6 GB; the rest
  were a loop that asked for 2 OCPU and 8 GB every 30 minutes. The attempts are
  not independent, since a region out of capacity refuses all of them, so the
  count does not give a rate. It shows that on that day creation at session
  start could not be relied on, and it does not show whether a smaller size or
  another week would differ.
- **Idle instances.** The Always Free page says Oracle may reclaim an instance
  that is idle for 7 days: CPU at the 95th percentile, network and, on A1,
  memory all under 20%. An instance used only during sessions would meet that.
  The same page says one or two A1 instances are allowed, and that the A1 shape
  can be resized, so a small instance could be created first and grown. Whether
  growing needs capacity too is not stated. These were read through a summary of
  the page and are to be read again before anything relies on them.

## Leaning

Nothing is chosen. The trials above show Arm64, remote control and the
same-VM proxy working on an emulated test guest, and show no Ampere capacity in
the home region over 17 hours, so the instance created for each session cannot
be assumed. A measured state of a live host that shows a gap is placed by
[the classification](../topics/security/policy/data-classification.md#placing-information).
If capacity appears, the leaning is:

An instance created for each session, if Arm64 and capacity are shown to work, since
the host already runs on demand and the node has no room for it. The stages that
build the host, its egress, its lifecycle and its access path wait on this, and
the zone project's first stage can finish. What would change it: Claude Code's
sandbox not working on Arm64, Ampere capacity often missing at session start,
or the provider credential in the creating job turning out harder to hold than
the node's room is worth.

If remote control works, the access path of ADR 0055 shrinks to a login the
maintainer already holds, and the proxy question becomes whether a same-VM
proxy under a separate user is enough for a host with nothing to steal but its
own token. That is a smaller claim than ADR 0053 makes, and it would need a
revision of it.

Capacity is the larger risk than the allowance: a session costs cents when
billed, but a destroyed instance may not come back. The first day found none.
If a longer, faster count also finds none, the held instance, the stopped
instance and the small paid instance are the options to take up, and the paid
one has no capacity to wait for.

Still to test on an instance: whether a managed setting outranks a conflicting
value in the agent's own settings, whether the file tool can read the Claude
login, and a longer count of creation attempts, faster than 30 minutes.
