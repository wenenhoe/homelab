---
id: ADR-0123
revision: 0
type: adr
title: "Preparing a series so no step of its recipe is carried out by hand"
short: "Preparing a series"
solution: "One command that checks the commits, builds the series file, replays it skipping only what the machine cannot run, and prints the handover"
summary: "How the author of a series builds and checks it before handing it over."
topic: repository-tooling
status: superseded
superseded_by: 1
weight: light
related: [ADR-0037, ADR-0112, ADR-0122]
---

# 0123. Preparing a series so no step of its recipe is carried out by hand

## Problem

A series must be handed over built on the current base, in the commit form, checked as far as the machine allows, with what was not checked said.

## Decision

`tools/deliver_series` takes the commits on top of the base and a plan of one line per layer.

- It fetches the base and refuses a branch that is not on its tip, or a tree with changes.
- It checks each commit's form and writes the series file outside the checkout.
- It probes what the machine has and skips only a hook whose need is not met, naming the reason. It installs nothing.
- It replays on a fresh clone and runs the push-stage hooks of each pull request.
- It runs only where `CLAUDE_CODE_REMOTE` is `true`, which does not show that a machine is disposable, and replays a commit on the stop list only when told its patch was read.
- It runs no Molecule scenario and lists each changed role as not verified.
- It prints the layers, those on the stop list or touching a hook, CI or tooling path, what was skipped, and the maintainer's commands.
- It reuses `land_series`'s stop list without changing that tool, and holds what is particular to this repository in one object. Nothing is built for a second one.

## Reconsideration triggers

Parallel Molecule runs become reliable enough to run on every delivery; a second repository needs the command; a session's failures turn out to be judgement, which no command would catch.
