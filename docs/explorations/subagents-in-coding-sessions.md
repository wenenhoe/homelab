---
id: EXP-subagents-in-coding-sessions
title: "Should a coding-agent session start subagents, and for what?"
type: exploration
status: open
summary: "What a session could hand to subagents (read-only work, bounded writes), what the series flow and project scope checks would need before writes run in parallel, and whether that is worth a new revision of the decision that bars them."
topic: security-hardening
related: [ADR-0122, ADR-0050, ADR-0051]
---

# Should a coding-agent session start subagents, and for what?

[ADR 0122 (Where coding-agent work runs)](../decisions/0122-where-coding-agent-work-is-built-and-tried/revision-000.md)
records that a session "starts no subagents", and
[`.claude/settings.json`](../../.claude/settings.json) denies `Agent` to carry it. The
decision gives no reason for that line beyond the session's isolation posture.
The question is whether to lift it, for what work, and what the delivery
process would have to change for subagents that write. It cannot be answered
yet because the cost of parallel writes sits in the series flow, which was
built around one author in one checkout, and no trial has run.

## What bears on it

- **The remote boundary does not move.** The invariant is that a session cannot
  write to the remote. It rests on the provider's and GitHub's settings, not on
  the `Agent` deny, and a subagent runs in the same machine under the same deny
  rules. What does change: subagents draw on the same account usage limits, and
  the ADR's own consequence that a session's report of what it verified is not
  evidence by itself now applies to a report of a report.
- **The deny is guidance.** [`hosted-sessions.md`](../topics/engineering/hosted-sessions.md#what-the-repository-sets)
  already says a deny rule is not a security boundary. Removing `Agent` from the
  list is a change to a stop-list path (`.claude/`) and so is read by the
  maintainer before it lands.
- **Revising an accepted decision.** ADR 0122 is `accepted`, so a deviation is a
  new revision that supersedes revision 0
  ([the decisions README](../decisions/README.md)). Its Alternatives would carry
  the options below that lost.
- **Scope is machine-checked per project.** A building project declares
  `allowed_paths`, and the project scope check fails a change to a file outside
  them ([Scope in the projects README](../projects/README.md#scope)). Stages of
  one project are sequential and have no stage-level dependencies, so work in
  parallel exists only across projects, and only where their globs do not
  overlap. Seven projects are `building` at the time of writing. Matching each
  `allowed_paths` against the tracked files, 15 of the 21 pairs are disjoint and
  six share files: `cd-agent` with `cd-agent-job-ssh-keys`
  (24 files, two projects of one super-project), `bind-mounted-config-files`
  (7) and `monitoring-host-isolation` (2); `cd-agent-job-ssh-keys` with
  `bind-mounted-config-files` and `monitoring-host-isolation` (1 each); and
  `coding-agent-network` with `network-boundary-checks` (3). The overlaps are
  mostly shared inventory, group variable and OpenBao policy files.
  `workstation-management` overlaps nothing, and the largest set of mutually
  disjoint projects is four (for example it, `coding-agent-network`,
  `bind-mounted-config-files` and `monitoring-host-isolation`). The
  count is of tracked files, so a glob that matches a file a stage will add
  is not tested.
- **Widening is its own earlier change.** A layer that needs a widened scope
  needs the widening merged first, and the series carries every widening in one
  early layer ([`writing-a-series.md`](../topics/engineering/writing-a-series.md#cutting-a-series)).
  Parallel workers that each find a missing path stall on the same maintainer
  step, and the widenings have to be collected before any worker starts.
- **Delivery assumes one author.** `deliver_series` takes every commit above
  `origin/main` in one checkout, and the stop hook compares `HEAD` with
  `refs/delivered/series` and runs `git cherry`
  ([`delivering-a-series.md`](../topics/engineering/delivering-a-series.md#the-record-and-the-stop-hook)).
  Commits written by workers on other branches have to be brought into plan
  order on one branch before a series is cut.
- **Commit form.** The committer is `Claude <noreply@anthropic.com>`, the author
  the maintainer, and the message ends with one `Co-Authored-By` line
  ([`conventions.md`](../topics/engineering/conventions.md#commits)). A worker's
  commit has to carry the same, and the replay is a late place to find one that
  does not.
- **One machine.** A session is one virtual machine with one Docker daemon.
  Concurrent Molecule scenarios and `pre-commit` runs share its cores and disk,
  and `post-checkout` regenerates the generated views when a worktree is added
  ([`pre-commit.md`](../topics/engineering/pre-commit.md)). The scenario names
  the session hook resolves to `127.0.0.1` are shared by every run.
- **Stop conditions already define a hand-back.** The projects README lists what
  stops an implementer and what the hand-back contains. That text would serve as
  the report a worker returns.
- **Not examined.** Whether the provider's subagents can be given a narrower
  tool set than the parent's, whether they share the parent's working tree by
  default, and how many may run at once. None of these is documented in this
  repository.

## Options

- **Keep the ban.** Nothing to build or review. It leaves the maintainer's own
  review and drift passes sequential, and keeps the deny as the only statement
  of a policy the ADR gives no reason for.
- **Read-only subagents.** Lift the deny and limit use by convention to work
  that edits nothing: scope sweeps with the `sweep_terms` searches, comparing
  `allowed_paths` across building projects, finding docs a superseded revision
  leaves stale, an independent review of a finished series against its
  acceptance criteria, and reading long check output for the failures. It needs
  the ADR revision and the settings change, and no change to delivery. The cost
  is a wrong summary, which a required file-and-line citation limits.
- **Bounded parallel writes.** Also allow workers that edit files, each in its
  own `git worktree` on its own branch, on stages of different projects with
  disjoint scopes. Only the parent runs `deliver_series`; workers return
  commits, and the parent brings them into plan order. It needs:
  - a rule in the series docs for who orders the commits and who delivers;
  - a pairwise disjointness check of `allowed_paths` before a fan-out, beside
    `suggest_project_scope`, and the widenings collected first;
  - the author, committer and trailer set for each worker's commits;
  - a limit or lock on concurrent Docker work;
  - the stop-condition hand-back as the required report.

  It costs the most review and the most new text, and the gain is bounded by how
  many projects are building with disjoint scopes at once.
- **Subagents for everything, including ADR and stop-list edits.** Lost before
  it starts: an agent's permitted ADR edits are limited by the decisions README,
  and a stop-list change has to be read by the maintainer whoever wrote it.

## Leaning

Read-only subagents first, with the ADR revision and the settings change as one
series, and parallel writes only after a trial on two projects whose scopes are
disjoint shows the ordering and identity rules hold. The trial would change this
if workers cannot be given their own worktree, or if the check on commit form
has to run per worker to be useful.
