---
id: EXP-readiness-evidence
title: "What readiness evidence beyond the weekly static review should the lab collect, and how often?"
type: exploration
status: open
summary: "What needs the lab or the calendar rather than the repository, how a result is carried into a session without being committed, and whether the static review should read the exercise cadence."
topic: backup-recovery
related: [ADR-0101, ADR-0100]
---

# What readiness evidence beyond the weekly static review should the lab collect, and how often?

A weekly static review reads one system a week against its service record and configuration. It cannot reach the
lab, and it does not read the exercise cadence of [ADR 0101](../decisions/0101-dr-exercise-cadence.md). A record can
match the configuration and still not match the lab: a port that is reachable, a backup that restores, an alert that
fires. What is open is the evidence that needs the lab or the calendar.

## What bears on it

- **A CI agent cannot produce live evidence.** It reads files. What a system does when probed is outside it.
- **The cadence is public** and keyed to a recovery tier: the kinds of exercise, how often each runs per tier, and
  a re-test on a material change are in ADR 0101. The results of an exercise are not recorded here.
- **What the static review does not do.** It picks systems by tier and rotation only. It does not flag an exercise
  past its cadence, and it does not review a system sooner because its record, catalog entry or compose file changed.
- **Not examined.** Where a result would be kept so a session can read it without it entering the repository, and
  whether "changed in the last month" belongs to the weekly review or to the review of a pull request.

## Options

- **A checklist the maintainer runs.** A short command list per system, its output read in a session and never
  committed. It costs the maintainer's time and gives the only evidence that can show the record true of the lab.
- **Cadence-driven runs of the static review.** A monthly run over systems changed in the last month, a read of the
  exercise rows that lists exercises past cadence, and a yearly review of every system. It costs a change-detection
  step and a second prompt section, and needs only the exercise rows.
- **Live evidence collected by the agent.** Not possible from CI.

## Leaning

The checklist first, because it answers what the static review cannot, then the overdue-exercise read. What would
change it: the checklist's output proves too heavy to read, in which case the cadence-driven runs carry more of it.
