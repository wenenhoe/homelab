---
id: EXP-workstation-placement
title: "What does the maintainer workstation still do, and where does it run?"
type: exploration
status: open
summary: "Whether the workstation stays WSL2 on the laptop, moves to a VM on the laptop or the node, or is replaced by a console that lands changes from any device plus a disposable host for when the console is down, and what each does to the push credential, the merging token and the node's memory."
topic: security-hardening
related: [ADR-0050, ADR-0055, ADR-0056, ADR-0058, ADR-0114]
---

# What does the maintainer workstation still do, and where does it run?

[ADR 0056](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md) makes the laptop the workstation, with the repo's checks in WSL2 under a memory cap. Two facts found while building it bear on that: a push credential held on a hardware token cannot sign for a git process in WSL2, and the memory VM 401 takes is mostly Molecule, which the workstation need not run. [ADR 0114](../decisions/0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md) (`working`) then moves landing to a console, which leaves the question of what the workstation is for. A sister question, [`coding-agent-host-placement.md`](coding-agent-host-placement.md), asks where the coding-agent host runs, and the two share a shape: a host that can be built for a use and thrown away.

## What bears on it

- **What the workstation does.** It reviews the coding agent's work, runs `pre-commit` and `pytest`, and lands a series with [`land_series`](../topics/engineering/landing-a-series.md). Landing pushes one branch for each layer and merges it with `gh pr merge --admin --merge`, so it uses two credentials: the push credential, and a GitHub API token for `gh`. ADR 0056 names the first only.
- **Where the checks already run.** `deliver_series` runs them in the agent's own session before a series leaves it, the replay in `land_series` repeats the ones that need no Docker, and CI runs all of them. Each layer merges to `main`, which is a deploy, so a layer that fails CI after earlier ones merged leaves a partial series live. The replay is what keeps that from costing a round trip.
- **Molecule need not run there.** A cloud session runs it ([`hosted-sessions.md`](../topics/engineering/hosted-sessions.md#running-molecule)), CI shards it across GitHub-hosted runners, and a scenario too big for a cloud session is left to CI.
- **A console can land from any device.** Gatehouse uploads a series, shows it, replays it, pushes the layers and merges them from a laptop, phone or tablet, with no shell and no code run on the device. `land_series` stays as the break-glass path and shares the library underneath. The merging token is a GitHub App user token that lives for one series.
- **Gatehouse is built for this repository alone.** Its App is installed on this repository only, and its merge waits on required checks that GitHub serves from a ruleset.
- **The second repository lands differently.** The private security repository is on a free plan, so GitHub serves it no rulesets and no required checks, and a change to it is one mbox file applied with `git am` ([`pre-commit.md`](../topics/engineering/pre-commit.md)), not a series. Gatehouse would need a profile for it that names its own checks and its own stop list, and it would show that repository's content on a DMZ host. What the profile would hold belongs on the private side, so this question records only that a second profile is needed.
- **A hardware-backed key signs only where its token is attached.** Windows' `ssh.exe` signs from a terminal and stalls when a WSL2 process starts it with piped input or output, which git does. A WSL2 `ssh` would need the token forwarded over USB. The operator key needs only the terminal case, so it can stay on the laptop whatever else moves.
- **A guest is not protected from its host.** A VM on the laptop keeps Windows from reading its files by default, but its disk is a file on the host and the host sees what is typed into it. WSL2 shares files with Windows both ways.
- **Series files are untrusted content.** A series from a cloud session is read, then replayed, and the replay runs code the patches change on the machine that holds the credentials ([the stop list](../topics/engineering/writing-a-series.md#the-stop-list)).
- **The audit assumes WSL2.** [`workstation_audit`](../topics/engineering/workstation.md#auditing-the-laptop) walks the Windows profile and the WSL2 home. If the workstation shrinks to a browser and a token, the audit shrinks with it.
- **What a credential can reach on the repository** is set by the repository's own settings. The decision records the reasoning, not the settings.
- **The node has little room.** Gatehouse adds a VM of 2 to 4 GiB ([`node-capacity.md`](node-capacity.md)), so a standing workstation VM on the node would be a second new host beside it.

Still to be found: whether ADR 0114 reaches `approved` and is built; whether a device-flow token can do an HTTPS `git push`, which ADR 0114 did not test (it tested only the merge); what Gatehouse's profile for the second repository holds, and whether showing that repository's content on a DMZ host is acceptable; and where a break-glass host can run so that it works when the node is down.

## Options

- **WSL2 on the laptop, as ADR 0056 has it.**
  - Cheapest: nothing new to run, and the memory cap already exists.
  - The push credential and the `gh` token sit on the machine used daily, with files shared with Windows.
  - A hardware-backed push key needs the token forwarded to WSL2, or a software key.
- **An Ubuntu VM on the laptop, under VirtualBox or another hypervisor.**
  - Windows no longer reaches the guest's files by default, and USB passthrough gives the guest the token.
  - A fixed share of a 16 GB laptop's memory, a hypervisor beside WSL2 and Hyper-V, and a second system to patch.
  - A compromised Windows session can still read the disk image and the keystrokes.
- **A small headless VM on the node, reached over SSH.**
  - The credentials leave the laptop. It replaces VM 401's development role, and a series is copied to it with `scp`.
  - The push key is a software key held on the VM, and the replay of untrusted patches runs beside it.
  - One more always-on host on a node with little headroom, and the "separate workstation machine or VM" that ADR 0056 considered and rejected.
- **Gatehouse lands every change, and a disposable host covers the case where it is down.**
  - No standing workstation holds a credential. Review, replay, push and merge run from any device without a terminal, and the laptop keeps only the operator key.
  - It depends on ADR 0114 being built, on a profile for the second repository (one instance with a profile for each, or an instance for each), and on the break-glass host.
  - **The break-glass host** is built when needed from a script, runs off the node so a node failure does not stop it, and runs `land_series`. It holds no key at rest. Its credential is a device-flow token, if that token can push. If it cannot, the fallback is a deploy key generated on the host and added to this repository for the run. A deploy key can push branches but cannot open or merge a pull request, so the merges are made by hand in GitHub, and it must be removed at teardown because GitHub gives it no expiry.
  - Gatehouse concentrates landing in one host, and its availability decides whether a change lands without the break-glass host.

## A new system

The last two options add one each. Gatehouse's own network, sign-in and token are [ADR 0114](../decisions/0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md)'s. What the break-glass host needs is open: where it runs, how it is built and thrown away, and what reaches GitHub from it.

## Leaning

Gatehouse for every change that lands, with a disposable break-glass host, because it removes the standing credential from the laptop, serves review and merge from any device without a terminal, and adds one host the node must already make room for. WSL2 stays until Gatehouse is built, and the operator key stays on the laptop. What would change it: ADR 0114 not reaching `approved`, a device-flow token that cannot push and a deploy key the maintainer will not manage, or a second repository whose profile turns out to need an instance of its own that the node cannot hold.
