---
id: EXP-console-second-repository
title: "Should the landing console serve a second target repository?"
type: exploration
status: open
summary: "Whether the console that lands series for this repository should also land changes for another one, and what that puts on an exposed host."
topic: deployment-platform
related: [ADR-0114]
---

# Should the landing console serve a second target repository?

[ADR 0114](../decisions/0114-remote-series-landing.md) decides a web console that lands a series from the
laptop or the phone over the tailnet. A change to another repository is one mbox file applied with `git am`
from a checkout, so it waits for the laptop. Whether the console should serve that repository too is not
decided.

## What bears on it

- **The credential.** The console's merge credential comes from a GitHub App installed on this repository
  alone, and its host sits in a DMZ and handles untrusted content.
- **What a second repository's changes carry.** A change to a repository whose content is not public puts
  that text on the console's host and renders it there.
- **The seam.** `land_series` is written for this repository: its stop list and default checks are in its
  code. [Stage 1 of the console's project](../projects/gatehouse.md#execution-plan) reads both from the target
  repository's configuration.
- **Uploads for two repositories.** A patch that only adds files applies to any tree, so a tool that takes
  uploads for two repositories has to refuse a file meant for the other.
- **Not examined.** Whether the second repository can have the rulesets the tool reads its required checks
  from, and whether the merge command it uses works there.

## Options

- **Leave it.** `git am` from a checkout. Nothing from the second repository reaches the console, and a change
  there cannot be applied away from the laptop.
- **`land_series` serves both from the laptop only.** The replay, pull requests and confirmations, with no
  second repository's text on an exposed host. It needs the per-repository settings and a refusal of a file
  meant for the other, and it still waits for the laptop.
- **The console serves both.** It reaches the phone, and adds a second App installation and credential to the
  console and the second repository's text to its host.
- **A second console on a host that is not in the DMZ.** It keeps that text off the exposed host, at the cost
  of another service to run.

## Leaning

Leave it until the first stage of the console's project has landed. What would change it: changes to the second
repository often waiting for the laptop.
