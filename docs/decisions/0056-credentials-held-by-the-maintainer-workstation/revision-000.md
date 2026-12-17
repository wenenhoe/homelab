---
id: ADR-0056
revision: 0
type: adr
title: Credentials held by the maintainer workstation
short: Workstation credentials
solution: The laptop holds only a hardware-backed key to the operator host and the coding-agent host key, and no push credential; Gatehouse lands every change, and a host built for one run lands it when Gatehouse is down
summary: Which credentials the maintainer workstation holds, so a compromised routine session finds no infrastructure credential to read and no standing credential that can write to the repository.
topic: security-hardening
status: working
relies_on:
  - adr: ADR-0058
    reason: "It assumes the controller moves off VM 401 to the operator host, which is the move ADR 0058 decides."
  - adr: ADR-0114
    reason: "It assumes a console that reviews, replays and merges a series from any device with a merge credential that lives for one series, and that has a profile for the private security repository, which is what ADR 0114 decides. Without the profile that repository keeps landing from a machine that holds a push credential."
---

# 0056. Credentials held by the maintainer workstation

## Problem

The maintainer workstation handles content from an untrusted host and from the web. It must hold no readable infrastructure credential, and no more of any other credential than its routine work needs.

## Context

The workstation is the maintainer's Windows 11 laptop, a general-purpose machine that the repo does not provision or configure. The `controller` is VM 401 today, per [`vm-provisioning.md`](../../topics/infra/vm-provisioning.md#vmid--vlan--ip-scheme): a desktop that runs Ansible, Tofu, and the `tools/` utilities and holds the push credential. [ADR 0058 (Operator work host)](../0058-where-operator-work-runs/revision-000.md) moves the controller off it, and VM 401 is decommissioned once the operator host runs the controller. Per [`secrets.md`](../../topics/security/secrets.md) the controller holds a file cache with three permanent exceptions: `main-domain` and the `openbao-controller-role-id` and `-secret-id` AppRole pair.

`main-domain` is not sensitive. It is cached rather than stored in Vault because host names, including OpenBao's own, must resolve before Vault is reachable, and `tools/openbao_utils/client.py` builds OpenBao's URL from it.

The AppRole pair retires once the CD agent and its AppRoles run the jobs ([`cd-agent-controller-approle-retirement.md`](../../projects/cd-agent-controller-approle-retirement.md), [ADR 0047 (First-credential bootstrap)](../0047-first-credential-bootstrap-for-automated-processes/revision-000.md)). One SSH key is shared across every managed host and possibly this machine ([`cd-agent.md`](../../projects/cd-agent.md)). Tofu's Proxmox, OPNsense, and state-backend credentials are kept in a file on the host that runs Tofu ([ADR 0048 (Tofu credentials)](../0048-where-tofu-credentials-live/revision-000.md)), and the CD agent's job list does not include Tofu. Under [ADR 0050 (Agent changes to production)](../0050-agent-authored-changes-reaching-production/revision-000.md) the push credential is held on the maintainer's side and not on the coding-agent host.

- **The checks need no credential and no laptop.** CI runs `pre-commit` at both hook stages (which includes ansible-lint) and `pytest ansible/tests/ tools/tests/` on GitHub-hosted runners with no secrets and no file cache; the tests seed their own placeholder values, and only the deploy-ordering check seeds placeholder secrets, in CI only. `deliver_series` runs the checks in the agent's session before a series leaves it, the replay in `land_series` repeats those that need no Docker, and a cloud session runs Molecule ([`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md#running-molecule)). Each layer merges to `main`, which is a deploy, so the replay is what keeps a layer that fails CI from leaving earlier ones live alone.
- **Landing needs two credentials.** [`land_series`](../../topics/engineering/landing-a-series.md) pushes one branch for each layer and merges it with `gh pr merge --admin --merge`, so it uses the push credential and a GitHub API token for `gh`.
- **Landing can leave the laptop.** [ADR 0114 (Remote series landing)](../0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md) lands a series from a console on its own VM, reached from a laptop, phone or tablet with no shell, merging with a GitHub App user token that lives for one series. It keeps `land_series` as the break-glass path.
- **A device-flow token does everything landing needs.** A spike with a GitHub App user token from device flow, on a scratch repository, fetched and pushed a branch over HTTPS, opened a pull request and merged it pinned to its head. The token expires after eight hours, and the spike's own token was left to expire.
- **A break-glass host can be created from the laptop with credentials that live only for the run.** A spike on Google Cloud logged in to `gcloud` into a temporary configuration directory, impersonated a service account that can only manage Compute, created an e2-micro VM with no service account attached, and reached it over ssh 301 seconds after the create call, with its package setup on 1 GB of memory included. The VM fetched from GitHub over HTTPS, was deleted, and the temporary directory was removed. One zone had no e2-micro capacity on the first try (`ZONE_RESOURCE_POOL_EXHAUSTED`), so the script tries the free-tier regions' zones in turn and falls back to e2-small.
- **The laptop holds neither credential.** It holds no push credential and no `gh` token, and its routine work runs without them.
- **A hardware-backed key signs only where its token is attached.** Windows' `ssh.exe` signs from a terminal and stalls when a WSL2 process starts it with piped input or output, which git does. The operator-host key is used from a terminal, so it stays on the laptop whatever else moves.
- **A guest is not protected from its host.** A VM on the laptop keeps Windows from reading its files by default, but its disk is a file on the host. WSL2 holds no credential and is no security boundary from Windows, so it follows the same rules as the laptop.
- **The node has little room.** Gatehouse adds a VM, so a standing workstation VM on the node would be a second new host beside it.
- **The second repository lands differently.** The private security repository is on a free plan, so GitHub serves it no rulesets and no required checks, and a change to it is one mbox file applied with `git am`, not a series. Gatehouse's App is installed on this repository alone and its merge waits on required checks that a ruleset serves.
- **The CD agent's own provisioning is outside its deploy loop** ([ADR 0044 (CD agent trigger)](../0044-prod-automation-trigger-and-execution/revision-000.md)), so a human path to the infrastructure must persist, which [ADR 0058 (Operator work host)](../0058-where-operator-work-runs/revision-000.md) gives a home.

**Threat model.** The adversary is a compromised routine session: an editor or terminal handling content produced on the coding-agent host, or a desktop assistant or browser handling untrusted content, in Windows or in WSL2. The assets are every infrastructure credential the account can read, the operator host the laptop can open, and `main`, which the CD agent deploys. The attack paths are a same-account read, use of the laptop's key by the compromised session, and a standing push credential read from the laptop.

## Decision

The laptop holds the SSH key for the coding-agent host ([ADR 0055 (Coding-agent client access)](../0055-maintainer-client-access-to-the-coding-agent-host/revision-000.md)) and one hardware-backed SSH key for the operator host ([ADR 0058 (Operator work host)](../0058-where-operator-work-runs/revision-000.md)) whose private half cannot be read from the laptop. It holds no GitHub push credential, no standing `gh` token and no other infrastructure credential: no shared SSH key, no OpenBao credential, no Tofu credential, no backup GPG key, no cached `main-domain`. Anything that needs one runs on the operator host.

This table shows which credentials the workstation holds and which it does not, as this revision decided it, not what it holds now.

| Credential | On the workstation |
| :--- | :--- |
| GitHub push credential | Not held |
| Standing `gh` token | Not held |
| SSH key for the coding-agent host | Held |
| Hardware-backed SSH key for the operator host | Held; its private half cannot be read from the laptop |
| Shared SSH key | Not held |
| OpenBao credential | Not held |
| Tofu credential | Not held |
| Backup GPG key | Not held |
| Cached `main-domain` | Not held |

**Landing.** Every change to this repository is reviewed and landed through Gatehouse, from any device, as ADR 0114 decides. The merge credential is the one-series token it mints, and no host holds a push credential between series. The private security repository lands the same way once Gatehouse has a profile for it, which is ADR 0114's to define.

**Until then.** VM 401 keeps landing changes with the push credential it holds, and revokes it in its retirement once a change has landed through Gatehouse. The laptop holds neither the push credential nor a `gh` token at any point.

**When Gatehouse is down.** A script run from the laptop creates a VM on Google Cloud, in a project of its own, so a node failure does not stop it. The script logs in to `gcloud` into a temporary configuration directory, impersonates a service account limited to Compute, creates the VM with no service account attached, tries the zones of the free-tier regions in turn, and falls back from e2-micro to e2-small when none has capacity. `land_series` runs on the VM under a device-flow token the maintainer approves for the run. The VM holds no credential at rest, and the script deletes it and the temporary directory at the end.

**The checks** run where they already do: the agent's session, the replay and CI. Once landing runs through Gatehouse, the laptop is not required to hold a checkout of the repo, and WSL2 is not part of the design.

Software that handles untrusted content with local tool access, such as a desktop assistant with file or tool access, does not run on the workstation, in Windows or in WSL2.

The credentials move to the operator host, not into thin air, and retire there as automation takes over: the AppRole pair through the retirement project, the shared key when it is split.

## Alternatives considered

- **WSL2 on the laptop holding the push credential and the `gh` token.** Cheapest. The credentials sit on the machine used daily with files shared with Windows, and a hardware-backed push key needs the token forwarded into WSL2.
- **An Ubuntu VM on the laptop.** Keeps Windows out of the guest's files by default and takes the token by USB passthrough, but the host still sees the disk image and the keystrokes, it fixes a share of a 16 GB laptop's memory and adds a hypervisor and a second system to patch. A modest gain over WSL2, not a boundary.
- **A small headless VM on the node, reached over SSH.** Takes the credentials off the laptop, but holds a software push key usable by anything on it, replays untrusted patches beside it, and is one more always-on host on a node with little headroom.
- **Gatehouse with no break-glass host.** Landing, including a fix to Gatehouse itself or to a failed deploy, would depend on one VM on the node.
- **A deploy key generated on the break-glass host for the run.** It can push branches but cannot open or merge a pull request, so the merges are made by hand, and GitHub gives it no expiry, so it has to be removed at teardown. The device-flow token does all three and expires by itself.
- **An Oracle Cloud instance.** The free Ampere shape has had reported capacity shortages in several regions, and a break-glass host has to start when it is needed.
- **Creating the host from the operator host.** It runs on the node, so a node failure takes it down with the host it would create.
- **A standing break-glass key kept on the laptop.** Puts back the credential this revision removes.
- **Identity tiers on the workstation** (driving, maintainer, operator accounts). Two extra identities to maintain, and an account boundary on a shared kernel is weaker than a machine boundary.
- **Wait for the CD agent to absorb the controller.** It absorbs deploys, maintenance, rotation, and freshness, not Tofu or break-glass access, and it is blocked on [ADR 0044 (CD agent trigger)](../0044-prod-automation-trigger-and-execution/revision-000.md).
- **Move operator work onto the CD agent.** Its provisioning is deliberately decoupled from the deploy loop, and running Tofu there would give it authority over the VMs that include itself.

## Consequences

- Deploys, Tofu applies, and break-glass work happen over SSH on the operator host, not on the workstation.
- The project holds a service account that can manage Compute and nothing else, and the maintainer's Google account is the identity behind each run. The laptop keeps no `gcloud` credential between runs, but a login in a browser session is a credential while it lasts, which is accepted.
- A zone may have no capacity when the host is needed. The fallback across zones and machine types makes that unlikely, and a run that finds none waits and tries again.
- Landing concentrates in one host. Its availability decides whether a change lands without the break-glass host, and what a compromise of it reaches is ADR 0114's.
- A compromised laptop session can still use the operator-host key when the maintainer authenticates with it: the hardware token stops the key being copied or used silently, but not what a compromised client sees or changes in a session the maintainer opens. This residual risk is accepted.
- A compromised laptop session can still approve a series in Gatehouse if it holds the signed-in browser. The fresh login for each series is the gate for that, and it is ADR 0114's.
- [ADR 0050 (Agent changes to production)](../0050-agent-authored-changes-reaching-production/revision-000.md) and [ADR 0055 (Coding-agent client access)](../0055-maintainer-client-access-to-the-coding-agent-host/revision-000.md) name the workstation as the place the push credential lives, and [`workstation.md`](../../topics/engineering/workstation.md) describes the laptop that way. Each needs its own edit when this revision is approved.
- The laptop is not converged from the repo, so the audit below is a script the maintainer runs, not a check that holds between runs.

## Invariants

- No infrastructure credential is readable on the workstation.
- Once landing runs through Gatehouse, no host the maintainer works from holds a credential that can write to the repository's GitHub remote between series. One lives for a series, in memory on Gatehouse or on a break-glass host built for the run.
- No credential on the coding-agent host can write to the GitHub remote ([ADR 0050 (Agent changes to production)](../0050-agent-authored-changes-reaching-production/revision-000.md)).

## Non-goals

- The operator host's design ([ADR 0058 (Operator work host)](../0058-where-operator-work-runs/revision-000.md)).
- How the controller authenticates once its AppRole is retired ([ADR 0047 (First-credential bootstrap)](../0047-first-credential-bootstrap-for-automated-processes/revision-000.md)).
- Where Tofu's credentials live ([ADR 0048 (Tofu credentials)](../0048-where-tofu-credentials-live/revision-000.md)).
- Gatehouse's network, sign-in and token, which are ADR 0114's, and where the coding-agent host runs.
- How provisioning authenticates to the off-site cloud account, which [ADR 0073 (Off-site cloud auth)](../0073-how-provisioning-authenticates-to-the-off-site-cloud/revision-000.md) decides and the break-glass service account does not.

## Validation

A scripted audit run on the laptop, over the Windows profile and the WSL2 home, lists credential-shaped paths (SSH keys, the file cache, Tofu and Proxmox tokens, OpenBao tokens, the backup GPG private key) and fails on any beyond the coding-agent host key and the operator-host key's handle file, which is useless without the token. It also fails on a push credential or a `gh` login.

## Reconsideration triggers

- Routine work keeps needing an infrastructure credential the workstation no longer holds.
- The residual risk of a compromised laptop session is judged unacceptable, and a separate workstation machine is reconsidered.
- Gatehouse does not reach `approved`, or a break-glass host cannot be had without a credential kept at rest.
- No zone and machine type the script tries has capacity when the host is needed.
