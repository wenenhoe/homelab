---
id: ADR-0122
revision: 0
type: adr
title: "Where coding-agent work is built and tried before delivery"
short: "Where coding-agent work runs"
solution: "Claude Code cloud sessions may do it alongside chat sessions, without the Claude GitHub App, and deliver series as before"
summary: "Where a coding agent can run a change before delivering it, without being able to alter what reaches main."
topic: security-hardening
status: superseded
superseded_by: 1
related: [ADR-0050, ADR-0051, ADR-0055, ADR-0096, ADR-0112]
---

# 0122. Where coding-agent work is built and tried before delivery

## Problem

A change written by a coding agent should have run, containers included, before it is delivered, and the machine it runs in must not be able to alter what reaches `main`.

## Decision

Claude Code cloud sessions may do coding-agent work alongside chat sessions. Neither replaces the other, and no process requires a cloud session.

- The Claude GitHub App stays off the repository, and GitHub is connected without sending the `gh` token. This is how a session meets the property of [ADR 0050 (Agent changes to production)](../0050-agent-authored-changes-reaching-production/revision-000.md) that the agent's environment cannot write to the remote.
- A session delivers a [series](../../topics/engineering/landing-a-series.md) as every other source of changes does. The maintainer reviews and lands it, and CI is the authority on what passes.
- A session has no connectors and no scheduled or triggered runs, starts no subagents, reaches only the environment's default network list and named additions, and is kept private.

The settings that carry this are in [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md).

An own host stays the fallback, should the provider's terms or plans change.

## Invariants

- A cloud session cannot write to the repository's GitHub remote.
- Nothing a session writes reaches `main` except through the maintainer's landing.

## Non-goals

- Replacing chat sessions, or unattended agent runs.
- Work on any other repository.
- The own host's design, which [ADR 0051 (Coding-agent isolation)](../0051-coding-agent-execution-isolation/revision-000.md) and its neighbours hold.

## Reconsideration triggers

- A GitHub write from a session that cannot be refused.
- The machine's workarounds breaking often.
- Sessions delivering changes they never ran.
- A change in the provider's terms, price or plans that matters here.
