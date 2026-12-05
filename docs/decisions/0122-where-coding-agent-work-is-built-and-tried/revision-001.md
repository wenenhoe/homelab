---
id: ADR-0122
revision: 1
type: adr
title: "Where coding-agent work is built and tried before delivery"
short: "Where coding-agent work runs"
solution: "Claude Code cloud sessions as before, with subagents that can only read, for named kinds of work"
summary: "Where a coding agent can run a change before delivering it, without being able to alter what reaches main."
topic: security-hardening
status: superseded
superseded_by: 2
supersedes: 0
related: [ADR-0050, ADR-0051, ADR-0055, ADR-0096, ADR-0112]
---

# Read-only subagents in a cloud session

## Problem

A change written by a coding agent should have run, containers included, before it is delivered, and the machine it runs in must not be able to alter what reaches `main`.

## Decision

A cloud session may start subagents that cannot change anything. Everything else revision 0 decided stays.

- The subagents are defined in the repository with a tool list of `Read`, `Grep` and `Glob`. They have no `Bash`, `Write`, `Edit` or `Agent`, so they cannot write a file, run a command or start another subagent.
- A session starts only those subagents. The general-purpose subagent, which inherits every tool, is not available.
- Nesting is off.
- The definition sets no model, so a subagent runs on the session's. The trials ran that way, and a call can override a definition's model, so a definition cannot enforce a choice. The model changes cost and accuracy, not what a subagent can do.
- They are used for work that edits nothing: sweeps for a term, comparing the `allowed_paths` of building projects, finding docs a superseded revision leaves stale, an independent review of a finished series against its acceptance criteria, and reading check output saved to a file for its failures.
- A report cites a file and line for each claim. The session checks a claim before relying on it or passing it on, and what it hands the maintainer says which findings came from a subagent.
- The session alone edits, commits and delivers. Subagents write nothing, so a series still has one writer.

The settings that carry this are in [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md).

## Invariants

- A cloud session cannot write to the repository's GitHub remote.
- Nothing a session writes reaches `main` except through the maintainer's landing.
- A subagent started in a cloud session writes no file and runs no command.
- A series has one writer.

## Non-goals

- Replacing chat sessions, or unattended agent runs.
- Work on any other repository.
- The own host's design, which [ADR 0051 (Coding-agent isolation)](../0051-coding-agent-execution-isolation/revision-000.md) and its neighbours hold.
- Subagents that write.

## Reconsideration triggers

- A GitHub write from a session that cannot be refused.
- The machine's workarounds breaking often.
- Sessions delivering changes they never ran.
- A change in the provider's terms, price or plans that matters here.
- A subagent that writes or runs a command despite its tool list.
- A pinned or cheaper model chosen for subagents, which needs the citation questions run again first.
- Review work held up by one session doing it step by step while three or more building projects have disjoint scopes.
