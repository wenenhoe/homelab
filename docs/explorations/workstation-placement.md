---
id: EXP-workstation-placement
title: "Where should the maintainer workstation run?"
type: exploration
status: open
summary: "Whether the workstation, where the repo's checks run and where a change is reviewed, pushed and landed, stays WSL2 on the laptop, moves to a VM on the laptop, or becomes a small VM on the node, and what each does to the push credential, the merging token and the node's memory."
topic: security-hardening
related: [ADR-0050, ADR-0055, ADR-0056, ADR-0058]
---

# Where should the maintainer workstation run?

[ADR 0056](../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md) makes the laptop the workstation, with the repo's checks in WSL2 under a memory cap. Two facts found while building it bear on that: a push credential held on a hardware token cannot sign for a git process in WSL2, and the memory VM 401 takes is mostly Molecule, which the workstation need not run. Where the workstation runs, and so where its credentials live, has more than one answer.

## What bears on it

- **What the workstation does.** It reviews the coding agent's work, runs `pre-commit` and `pytest`, and lands a series with [`land_series`](../topics/engineering/landing-a-series.md). Landing pushes one branch for each layer and merges it with `gh pr merge --admin --merge`, so it uses two credentials: the push credential, and a GitHub API token for `gh`. ADR 0056 names the first only.
- **Molecule need not run there.** A cloud session runs it ([`hosted-sessions.md`](../topics/engineering/hosted-sessions.md#running-molecule)), CI shards it across GitHub-hosted runners, and the replay in `land_series` runs only the checks that need no Docker. What is lost is a local loop for scenarios, and a scenario too big for a cloud session is left to CI.
- **A hardware-backed key signs only where its token is attached.** Windows' `ssh.exe` signs from a terminal and stalls when a WSL2 process starts it with piped input or output, which git does. A WSL2 `ssh` would need the token forwarded over USB. A process on another machine cannot use a token plugged into the laptop without agent or USB forwarding.
- **A guest is not protected from its host.** A VM on the laptop keeps Windows from reading its files by default, but its disk is a file on the host and the host sees what is typed into it. WSL2 shares files with Windows both ways.
- **Series files are untrusted content.** A series from a cloud session is read, then replayed, and the replay runs code the patches change on the machine that holds the credentials ([the stop list](../topics/engineering/writing-a-series.md#the-stop-list)).
- **The audit assumes WSL2.** [`workstation_audit`](../topics/engineering/workstation.md#auditing-the-laptop) walks the Windows profile and the WSL2 home. Another place needs the audit to run there, and the laptop to keep a check of its own.
- **What a credential can reach on the repository** is set by the repository's own settings. The decision records the reasoning, not the settings.

Still to be found: whether `usbipd-win` lets a WSL2 `ssh` sign with the token, how much memory the checks need without Molecule, and whether `land_series` could open a pull request and leave the merge to the maintainer.

## Options

- **WSL2 on the laptop, as ADR 0056 has it.**
  - Cheapest: nothing new to run, and the memory cap already exists.
  - The push credential and the `gh` token sit on the machine used daily, with files shared with Windows.
  - A hardware-backed push key needs the token forwarded to WSL2, which takes it from Windows while attached, or a software key.
- **An Ubuntu VM on the laptop, under VirtualBox or another hypervisor.**
  - Windows no longer reaches the guest's files by default, USB passthrough gives the guest the token, and downloads stay in the guest.
  - A fixed share of a 16 GB laptop's memory, a hypervisor beside WSL2 and Hyper-V, and a second system to patch.
  - A compromised Windows session can still read the disk image and the keystrokes, and the token is not usable from Windows while attached. The audit moves into the guest.
- **A small headless Ubuntu Server VM on the node, reached from the laptop over SSH with a hardware-backed key.**
  - The push credential and the `gh` token leave the machine used daily. Memory is modest with no Molecule, and it replaces VM 401's development role. A series is copied to it with `scp` and landed there, and no desktop assistant or X11 forwarding is involved.
  - The push key is a software key held on the VM, usable by anything running there, with no touch to push. The replay of untrusted patches runs beside the credentials, so the stop list carries more.
  - It is one more always-on VM on a node with little headroom ([`node-capacity.md`](node-capacity.md)). It cannot be the operator host, which holds no push credential, and it is the "separate workstation machine or VM" that ADR 0056 considered and rejected.

## A new system

Only the last option adds one, and what it needs is open: a zone and a firewall that lets it reach GitHub and nothing else, a flow from the laptop to its SSH port, its memory and cores, and how it is rebuilt.

## Leaning

The last option fits the shared-laptop threat and the memory motive best, at the price of a hardware-backed push key. A VM on the laptop is a modest gain over WSL2, not a boundary. WSL2 stays if a token can be forwarded to it and the memory is acceptable. A way to use a hardware-backed key from the VM, or a `land_series` that leaves the merge to the maintainer, would change this.
