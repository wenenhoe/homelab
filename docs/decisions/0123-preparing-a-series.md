---
id: ADR-0123
revision: 1
type: adr
title: "Preparing a series so no step of its recipe is carried out by hand"
short: "Preparing a series"
solution: "The same command, which also records what it delivered, and a stop hook that asks once for a delivery that is owed"
summary: "How the author of a series builds and checks it before handing it over, and how a session that ends with commits and no delivery is asked for one."
topic: repository-tooling
status: accepted
weight: light
---

# 0123. Preparing a series so no step of its recipe is carried out by hand

## Problem

A series must be handed over built on the current base, in the commit form, checked as far as the machine allows, with what was not checked said. A session that ends with commits and no series hands over none.

## Context

- Revision 0 put the recipe in one command. A command that is not run refuses nothing.
- `git cherry` marks a commit `-` once an equal patch is on `main`, so a landed series is not owed again. It cannot show a series built but not yet landed, so a hook without a record would ask after every reply.

## Decision

`tools/deliver_series` takes the commits on top of the base and a plan of one line per layer.

- It fetches the base and refuses a branch that is not on its tip, or a tree with changes; it checks each commit's form and writes the series file outside the checkout.
- It probes what the machine has and skips only a hook whose need is not met, naming the reason. It installs nothing.
- It replays on a fresh clone, runs the push-stage hooks of each pull request, and runs no Molecule scenario, listing each changed role as not verified.
- It runs only where `CLAUDE_CODE_REMOTE` is `true`, which does not show a machine is disposable, and replays a commit on the stop list only when told its patch was read.
- It prints the layers, those on the stop list or touching a hook, CI or tooling path, what was skipped, and the maintainer's commands.
- It reuses `land_series`'s stop list unchanged and holds what is particular to this repository in one object.
- When the series file is written and replayed, it records the commit it delivered as the ref `refs/delivered/series`. A build-only run records nothing.
- A `Stop` hook in `.claude/settings.json`, in a cloud session only, blocks the end of a reply once when `git cherry` finds a commit above `origin/main` not on it and the record is not `HEAD`. It allows the stop when git cannot answer, when none is owed, and when a stop hook already continued the turn.

## Alternatives considered

- **Trim the prose by hand.** The steps stay manual.
- **The hook with no record, or reading the transcript.** The first cannot tell a delivered series that has not landed from none; the second lags the turn.
- **A marker file.** `deliver_series` refuses an untracked change; a ref is none.
- **A check in `land_series` or a `commit-msg` hook.** That tool is changed by hand, and a hook runs only where installed.
- **Running Molecule in the command.** Slow, and needs Docker.

## Reconsideration triggers

Parallel Molecule runs become reliable; a second repository needs the command; a session's failures turn out to be judgement; the hook asks for a delivery held back on purpose often enough to be noise.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 1 | 2026-11-30 | Makes the command record what it delivered, and adds a stop hook that asks once for a delivery that is owed. | A command that is not run refuses nothing, and a session that ends with commits and no series hands over none. |
| 0 | 2026-11-28 | The first solution. | |
