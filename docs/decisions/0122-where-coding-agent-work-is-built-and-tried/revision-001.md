---
id: ADR-0122
revision: 1
type: adr
title: "Where coding-agent work is built and tried before delivery"
short: "Where coding-agent work runs"
solution: "Claude Code cloud sessions as before, with subagents that can only read, for named kinds of work"
summary: "Where a coding agent can run a change before delivering it, without being able to alter what reaches main."
topic: security-hardening
status: accepted
supersedes: 0
related: [ADR-0050, ADR-0051, ADR-0055, ADR-0096, ADR-0112]
---

# Read-only subagents in a cloud session

## Problem

A change written by a coding agent should have run, containers included, before it is delivered, and the machine it runs in must not be able to alter what reaches `main`.

## Context

Everything revision 0 decided about the machine stands: a disposable provider virtual machine with Docker, the Claude GitHub App off the repository, GitHub connected without the `gh` token, no connectors and no scheduled runs, a default network list with named additions, and a private session. What changes is whether the session may start subagents. Revision 0 barred them and gave no reason beyond the session's isolation posture.

- The no-write property does not rest on that bar. It rests on the provider's and GitHub's settings. A subagent runs in the same machine, and the provider documents that permission deny rules apply to it, so the repository's denies of `git push`, `gh` and the GitHub and session-control MCP servers carry over.
- A subagent's tools can be narrowed. A definition lists the tools it may use or the tools it may not, and an entry with a specifier removes the whole tool, not only the matching commands.
- In a trial, the denies of `Agent(general-purpose)`, `Agent(Explore)` and `Agent(Plan)` were refused by name from the project settings, and the repository's own subagent started. The provider documents the deny form of the rule and no allow form.
- In the same trial a subagent with `Read`, `Grep` and `Glob` made no file and ran no command when asked to, and the working tree stayed clean. Its tool list also showed `SubagentHandback`, which its definition does not name, and the three tools take an optional `_host` parameter that selects an attached machine, of which a session has none.
- The nesting depth is read from the repository's settings. At a depth of one a subagent that was defined with the `Agent` tool was not offered it, and at two it started a subagent.
- Six questions of different kinds were put to the subagent: a list across files, an absence, a count, a reading of a saved check log, a comparison of headings, and a stale-doc search that read a successor revision. None had an invented citation, and what it said it had not read was accurate. One cited line was off by one. A report is still checked before it is relied on.
- A subagent starts in the session's working directory and shares its files. It can start subagents of its own, up to three layers down, unless nesting is turned off.
- Its requests count toward the account's usage limits, and its result returns to the session as text.
- Review of a finished series, sweeps of the repository for a term, comparisons across projects' scopes and reading long check output are work that edits nothing and is done one step at a time today.
- A session's report of what it verified is not evidence by itself. A subagent's report is a report of a report.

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

## Alternatives considered

- **Keep the bar.** Nothing to build or review. It leaves the review and drift passes sequential, and the deny the only statement of a policy that has no reason written down.
- **Subagents that write, each in its own worktree on its own branch, on stages of projects with disjoint scopes.** Lost for now. At the time of writing, 15 of the 21 pairs of the seven building projects have disjoint scopes, and the largest set of mutually disjoint ones is four, so the gain is small. The cost is a rule for who orders the commits and who delivers, since the series flow and its stop hook assume one author in one checkout; a disjointness check of `allowed_paths` before a fan-out, with every widening collected first; the author, committer and trailer set for each worker's commits; a limit on concurrent Docker work, since a session has one machine and one daemon; and a worktree that starts from the default branch and not from the session's `HEAD`.
- **Subagents for everything, including decision and stop-list edits.** An agent's permitted decision edits are limited by [the decisions README](../README.md), and a stop-list change is read by the maintainer whoever wrote it.
- **Subagents that inherit every tool, limited to reading by instruction.** The tools are what a subagent can do, and an instruction is what it is asked to do.

## Consequences

- The `Agent` deny in [`.claude/settings.json`](../../../.claude/settings.json) becomes a deny of each built-in subagent, a nesting depth of one, and an agent definition in `.claude/agents/`. A subagent added at the user level or by a plugin is not denied. That is a change to a stop-list path, read by the maintainer before it lands.
- Subagents draw on the same usage limits as the session.
- The review of a series by a subagent is a second reading and not a CI result. CI is still the authority on what passes.
- A report that is wrong costs the session a wasted step and nothing more, because no subagent writes and the session checks what it relies on.
- The behaviour is described in [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md), which this revision's implementation updates.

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

## Validation

By hand, in a session: the refused writes are tried again, on a scratch repository, after a change to the GitHub connection or the environment, and a subagent is asked to write a file and run a command, which it must refuse, after a change to its definition or to the settings that carry it.

## Reconsideration triggers

- A GitHub write from a session that cannot be refused.
- The machine's workarounds breaking often.
- Sessions delivering changes they never ran.
- A change in the provider's terms, price or plans that matters here.
- A subagent that writes or runs a command despite its tool list.
- A pinned or cheaper model chosen for subagents, which needs the citation questions run again first.
- Review work held up by one session doing it step by step while three or more building projects have disjoint scopes.

## Revision notes

- Revision 0 started no subagents. This revision lets a session start read-only ones and keeps every other decision.
- The option of subagents that write moved from the question it was weighed in to Alternatives, with its costs and the trigger that would reopen it.
