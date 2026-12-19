---
id: PROJ-vm-lifecycle-tofu
title: One VM lifecycle for Tofu roots
type: project
status: not-started
blocked: false
summary: Give vm_lifecycle a Tofu driver, one candidate loop and a record of live runs, so scratch, OCI and Google VMs are built and torn down by one command each.
decision: ADR-0104/next
plan: draft
super_project: tofu-vm-provisioning
---

# One VM lifecycle for Tofu roots

Three places build a throwaway VM and each carries its own copy of the same
steps. `tools/vm_lifecycle` creates a Google VM and retries across zones.
`tools/scratch_run` runs `tofu init`, `apply` and `destroy` for its canary VM, and
[`ubuntu-vms.md`](../topics/infra/tofu/ubuntu-vms.md#scratch-ubuntu-vm) asks a person to
type the same commands. The OCI trials for the coding-agent host add a third loop
that retries until a zone has capacity. Nothing records what a run built, so
teardown is remembered by hand. Staged because the driver, the loop and the OCI
root are separate reviewable changes.

## Scope

The Tofu driver, the candidate loop and the run record in
[`vm-lifecycle.md`](../topics/engineering/vm-lifecycle.md)'s package, the change of
`scratch_run`'s canary VM and the scratch-VM docs to call them, and an OCI root that
the package can build. Not in scope: the gateway flow engine in `scratch_run`,
`land_from_vm`'s GitHub sign-in, the two ssh transports, which host runs an unattended
loop and how its unit and credential are installed (the coding-agent host's project),
and which cloud's free allowance pays for which host. The Google landing VM moves onto
the driver only if the decision's assumptions hold; until the revision settles them it
stays on the SDK provider.

This project runs standalone of
[`gcp-e2-micro-provisioning.md`](gcp-e2-micro-provisioning.md): that project's module is
a persistent root applied from the operator host, and uses the driver only if it exists
when that stage is built.

## Decision

Implements [ADR 0104 (Python client libraries)](../decisions/0104-python-client-libraries.md)'s
pending revision, still `working`, so this is a draft plan until it is `approved`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Tofu driver and run record | Not started | one command builds the scratch Ubuntu VM from `tofu/scratch/ubuntu`, `list` shows it and `down` destroys it; `scratch_run`'s canary VM and the scratch-VM doc call the driver and hold no `tofu` command of their own; a failed destroy keeps the record |
| 2 | Candidate loop | Not started | the Google zone loop runs on the shared loop with its behaviour unchanged, and unit tests cover capacity, throttle, fatal and a partial create that is destroyed before the next candidate |
| 3 | OCI root and provider | Not started | `tofu validate` passes on the OCI root and one command builds and destroys an OCI instance in a scratch compartment through the Tofu-backed provider, leaving no record behind |
| 4 | Unattended repeat | Not started | the command repeats stage 3's create until a deadline, with an interval and jitter, a lock against a second copy and a log outside the repo, and stops on the first destroy that fails |

Stage status is `Not started`, `In progress`, or `Done`.

## Acceptance criteria

- [ ] A scratch VM, an OCI instance and a Google VM are each built and destroyed through the package's commands, and `list` names whatever is live.
- [ ] No `tofu` command is built in `scratch_run` or in a topic doc's command block.
- [ ] A run's state and keys are outside the checkout and removed with its record.
- [ ] ADR 0104's pending revision is `accepted`, its assumptions settled.
- [ ] The resulting behavior is described in `vm-lifecycle.md`, not only here.

## Agent handoff

- **Allowed to change:** documentation only until ADR 0104's revision is `approved`.
- **Must not change:** `tools/land_from_vm/` beyond calling the seam it already uses, the gateway flow engine in `tools/scratch_run/`, or a credential or state file in a commit.
- **Required checks:** `pre-commit run --all-files`, and the unit tests under `tools/tests/` for each package touched.

## Risks

- A landing VM that defaults to an `e2-micro` in the free-tier regions draws on the same
  allowance as an off-site monitor in the same billing account, and the allowance is by
  hours there. [`gcp-e2-micro-provisioning.md`](gcp-e2-micro-provisioning.md) has the
  monitor's side. OCI meters its micro shapes by count, so which cloud builds which host
  is a choice for that host's record, and a change to where landing runs is
  [ADR 0056 (Workstation credentials)](../decisions/0056-workstation-credentials.md)'s.
- The OCI resource and argument names in the trial kit were written from memory and
  never validated; stage 3's `tofu validate` is the first check.
- A Tofu root on the laptop leaves `*.tfstate` and keys there until a record is removed.
  `workstation_audit` flags such a file, so a run that dies shows up there.

## Open items

- Whether Tofu diagnostics carry the capacity and throttle errors the classifier needs (an
  assumption in the decision).
- A catalogue of free-allowance slots per cloud, checked when a run is created, so two
  callers do not contend for one. Add it when a second caller does.
- How the scratch VM's defaults (VM id, zone, key) are kept so the command takes none.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
