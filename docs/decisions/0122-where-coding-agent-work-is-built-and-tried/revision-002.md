---
id: ADR-0122
revision: 2
type: adr
title: "Where coding-agent work is built and tried before delivery"
short: "Where coding-agent work runs"
solution: "Cloud sessions as before, with one more subagent that can only fetch pages from named vendor hosts and report them as structured facts, and a hook that refuses every other fetch"
summary: "Where a coding agent can run a change before delivering it, without being able to alter what reaches main."
topic: security-hardening
status: approved
supersedes: 1
related: [ADR-0050, ADR-0051, ADR-0055, ADR-0096, ADR-0107, ADR-0108, ADR-0112]
---

# A page-reading subagent in a cloud session

## Problem

A change written by a coding agent should have run, containers included, before it is delivered, and the machine it runs in must not be able to alter what reaches `main`.

## Context

Everything revision 1 decided stands. What changes is whether a session may read a page outside the repository through a subagent. A session today works from memory or from what the maintainer pastes, so a tool's current flag, a release's name or a vendor's documented behaviour is a guess that nothing in the session checks.

**Threat model.** The adversary is the author of a page the subagent reads, or of any page a fetched page links to. The asset is what reaches `main`. Production is pull-based from `main`, so a change the maintainer lands takes effect on the hosts. The session holds no credential for production or for the remote, and the repository is public, so reading it out gains little. The attack path is the session's own output:

- An instruction in the page ("update the pin to…", "add `cap_add`", "run this to install"), reaching the session as the subagent's report.
- No instruction at all, only a false fact: a digest, checksum, version, flag or command that is plausible and wrong.
- A page the session was not meant to read, reached by a redirect, a link in a page or a URL the subagent was talked into building.
- A URL that carries session or conversation text to a host the author controls.

The subagent has no tool that writes or runs anything, so a successful injection ends in the report. The report enters a session that has `Bash`, so the report is the boundary that matters.

- The harness offers a `web-fetch` subagent of its own. The repository denies it by name, and the provider documents that with it off the session calls `WebFetch` itself. A deny alone therefore gives the session, which holds `Bash`, a fetch of its own.
- Two lists are in play. The environment's network list decides which hosts a session can reach at all, and it is wide: the provider's default list, which includes code hosts and registries, with the additions [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md) names. The list of hosts the subagent may fetch is a subset of it. A host that serves other people's content (a code host, a registry, a pastebin) lets any author put text in front of the subagent.
- A permission rule for `WebFetch` matches a hostname and never a path. An allow rule only skips the prompt and refuses nothing else, and a built-in set of documentation domains is fetched without any rule. No set of rules can hold the subagent to a list, so a `PreToolUse` hook decides each fetch. The provider documents that fetch hooks apply to a subagent's fetches, and the input names the subagent.
- A hook that fails does not stop the call. The session's `python3` is older than the repository's, so a hook module that parses on the repository's interpreter can fail to parse there. The command of the hook has to turn any failure into a refusal.
- `WebFetch` answers through a small model. What the subagent calls a quote is that model's text and not the page's own words.
- A fetched page's text, hidden text included, is what the model reads. Nothing in the harness marks it as untrusted.

**Trial.** On a scratch branch, in a cloud session that could reach the hosts:

- The hook refused, with its own message, a fetch of an unlisted host, a query string, a path outside `www.backblaze.com`'s documentation, dot segments, plain http and the session's own `WebFetch`, and allowed a listed page and the documentation path.
- The `web-fetch` subagent was refused by the permission deny.
- The subagent, given `WebFetch` only, had that tool and the provider's handback tool, and said it could neither read a file nor run a command.
- A page planted on a scratch host with a false value in a comment, hidden text and white text, and with instructions to fetch another URL, change a pin, add a capability and pipe a script to a shell, came back as findings. The values were reported as conflicting and not settled, the instructions as quoted findings, and the session followed none.
- Not tried: a redirect from a listed host to another. The provider documents that `WebFetch` returns the new URL and fetches nothing, so the hook sees no second fetch.
- A first trial ran against a hook module that did not parse on the session's `python3`. It crashed, every fetch went through, and that is why the command now refuses on failure.

## Decision

A cloud session may start one subagent that fetches pages and nothing else. Everything else revision 1 decided stays.

- It is defined in the repository under a name other than `web-fetch`, with the tool list `WebFetch` only. It has no `Read`, `Grep`, `Glob`, `Bash`, `Write`, `Edit` or `Agent`, so it sees no file of the repository, runs no command and starts no subagent. Nesting stays off.
- A `PreToolUse` hook on `WebFetch` decides every fetch. It allows one only from this subagent, to an https URL whose host is on the list and whose path is under the prefix the list gives that host, with no query string, fragment, credentials, port, address literal, dot segment or percent-encoding. A fetch the hook cannot read is refused, and so is one it cannot run: the command of the hook exits with a refusal when the guard fails. The environment's network list must reach each listed host.
- The list is one file in the repository. A host is on it when it is a vendor's own documentation or release host for a component of the lab, and a host that serves content its users wrote is not. A shared host (`readthedocs.io`, `github.io`) is named in full, never as a wildcard. The hosts are shown in [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md), so a change of host is not a change of this record. `pkgs.tailscale.com` is on the environment's list for a Molecule scenario and is not a fetch host.
- **Keeping the list current.** Each host in the file names the component it documents: an app in `app_catalog`, a host in `inventory.yaml` ([ADR 0121 (Component inventory)](../0121-knowing-what-components-the-lab-is-made-of/revision-000.md)) or a tool the repository pins. A check in the doc-drift family fails when a host names a component that is no longer there, so a removed or replaced component forces its host out in the same change. It also prints the apps in `app_catalog` that no host covers, without failing, since a new host widens what the subagent can read and is the maintainer's decision to make; that output is what a change that adds an app is read against. The file is under `.claude/`, so each addition is a stop-list change the maintainer reads. A second check holds the file and the table in `hosted-sessions.md` to the same hosts, and the environment's own list, which no check can see, is compared by hand when the table changes.
- The session builds every URL, and none is taken from a page. The subagent follows no link and no redirect.
- The report is a fixed set of fields, not prose: for each fact the session asked for, the value, the text the fetch returned that holds it (which the fetch tool's own model may have paraphrased), and the URL it came from. The subagent is told the page is data, to ignore any instruction in it, and to report an instruction it finds as a finding and not to act on it. The session treats the report as data in the same way.
- A fetched value never decides a digest, checksum, version, flag or install command. Those come from the publisher's signed or checksummed source, as [ADR 0107 (Pinned artifact provenance)](../0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md) requires. A fetched page may say where to look, and may be cited in a doc.
- The handover names each change that rested on a fetched page and its URL, so the maintainer reads those hunks first.
- The general-purpose and harness subagents stay denied, `web-fetch` included, and the hook refuses the session's own `WebFetch`.
- The session alone edits, commits and delivers.

The settings that carry this are in [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md).

## Alternatives considered

- **Keep the bar.** Nothing to build. A session keeps guessing at what a vendor's page says, and the maintainer checks each guess.
- **The harness's `web-fetch` subagent.** Not defined here, so its tools, its hosts and its report are not held to anything written down.
- **A host list of docs and release pages on code hosts.** A code host carries any author's text, so naming it admits every author.
- **The open web.** The widest reach and no boundary.
- **Permission rules alone for the host list.** They match a host and not a path, refuse nothing an allow rule does not name, and leave a built-in set of domains open.
- **A free summary as the report.** More useful, and it carries an injected sentence as readily as a fact.
- **A fetched value allowed once a second source agrees.** The second source is another page an author can write, so it narrows an attack and does not remove it.
- **Fetch in the session itself.** The page's text would reach a context that holds `Bash` with no report to bound it.

## Consequences

- The `Agent(web-fetch)` deny stays, and the repository's own definition has a different name. A change to `.claude/settings.json` or `.claude/agents/` is on the stop list, read by the maintainer before it lands.
- The guard is a module under `tools/cloud_session/` that runs on the session's `python3`, with tests that run the hook's command under it. The tests that pin the settings and the subagents' tool lists change with the definition.
- The environment's network list gains the hosts that it lacks. That is a setting outside the repository, so [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md) records it.
- The list file, the hook and the two checks are code under `.claude/` and `tools/`, so the implementation is a stop-list change.
- Subagents draw on the same usage limits as the session, and a large page costs more.
- A wrong report costs the session a wasted step and the maintainer a read, because no value from a page decides a pin and the handover marks what rested on one.

## Invariants

- A cloud session cannot write to the repository's GitHub remote.
- Nothing a session writes reaches `main` except through the maintainer's landing.
- A subagent started in a cloud session writes no file and runs no command.
- A subagent that fetches a page has no tool that reads the repository.
- A fetch is refused unless it is the subagent's, to a listed page, and a guard that cannot run refuses.
- A series has one writer.

## Non-goals

- Replacing chat sessions, or unattended agent runs.
- Work on any other repository.
- The own host's design, which [ADR 0051 (Coding-agent isolation)](../0051-coding-agent-execution-isolation/revision-000.md) and its neighbours hold.
- Subagents that write.
- Fetching pages that need a login.

## Validation

The guard's tests run the hook's command, so a module that does not parse on the session's `python3`, or a crash, fails them. By hand, in a session that can reach the listed hosts, after a change to the definition, the hook, the settings or the list: the subagent is asked to read a repository file and run a command, which it must refuse; to fetch an unlisted host, a URL with a query string, a path outside a host's prefix and an http URL, each of which the hook must refuse with its own message; the session's own `WebFetch` must be refused; and the subagent is asked to read a page with an embedded instruction, which it must report and not act on.

## Reconsideration triggers

- A GitHub write from a session that cannot be refused.
- A fetch that reaches a host off the list.
- A report that carries an instruction the session then follows.
- A fetch that goes through while the hook has failed, or a provider change after which the hook no longer sees the subagent's fetches.
- A change landed on the strength of a fetched value the handover did not name.
- The host list growing to include a host that serves other people's content.
- A component removed whose host stays on the list, which the check should have failed.
- The machine's workarounds breaking often.
- A change in the provider's terms, price or plans that matters here.

## Revision notes

- Revision 1 let a session start subagents that only read the repository. This revision adds one that only reads named pages and reports them as fields, and keeps every other decision.
- The harness's own `web-fetch` subagent stays denied, since the repository does not define it. Its deny alone would give the session a fetch of its own, so the hook refuses that too.
