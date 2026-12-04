---
id: ADR-0122
revision: 2
type: adr
title: "Where coding-agent work is built and tried before delivery"
short: "Where coding-agent work runs"
solution: "Cloud sessions as before, with one more subagent that can only fetch pages from named vendor hosts and report them as structured facts"
summary: "Where a coding agent can run a change before delivering it, without being able to alter what reaches main."
topic: security-hardening
status: working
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

- The harness offers a `web-fetch` subagent of its own. The repository denies it by name, since it is not defined here.
- Two lists are in play. The environment's network list decides which hosts a session can reach at all, and it is wide: the provider's default list, which includes code hosts and registries, with the additions [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md) names. The list of hosts the subagent may fetch is a subset of it, and only the subagent's own permission rule enforces that subset. A host that serves other people's content (a code host, a registry, a pastebin) lets any author put text in front of the subagent.
- The provider documents permission rules that name a domain for a fetch tool. Whether a subagent honours them is not yet tried here.
- A fetched page's text, hidden text included, is what the model reads. Nothing in the harness marks it as untrusted.

## Decision

A cloud session may start one subagent that fetches pages and nothing else. Everything else revision 1 decided stays.

- It is defined in the repository under a name other than `web-fetch`, with the tool list `WebFetch` only. It has no `Read`, `Grep`, `Glob`, `Bash`, `Write`, `Edit` or `Agent`, so it sees no file of the repository, runs no command and starts no subagent. Nesting stays off.
- It fetches only the hosts below, each the vendor's own documentation or release host for a component of the lab. The environment's network list must reach each of them, and the subagent's permission rule, which refuses any other host before a fetch is attempted, is what holds the subset. A host that serves content its users wrote is not named.

  | Host | Covers |
  | :--- | :--- |
  | `ansible.readthedocs.io`, `docs.ansible.com` | Ansible, Molecule, `ansible-lint` |
  | `docs.docker.com` | Docker Engine and Compose |
  | `caddyserver.com` | Caddy |
  | `openbao.org` | OpenBao |
  | `smallstep.com` | step-ca and `step` |
  | `docs.opnsense.org` | OPNsense |
  | `rclone.org` | rclone |
  | `docs.renovatebot.com` | Renovate |
  | `beszel.dev` | Beszel |
  | `docs.astral.sh` | `uv` and `ruff` |
  | `docs.pytest.org`, `docs.python.org` | pytest, Python |
  | `opentofu.org` | OpenTofu |
  | `developers.cloudflare.com` | Cloudflare R2 |
  | `docs.oracle.com` | Oracle Cloud |
  | `code.claude.com` | Claude Code |
  | `tailscale.com` | Tailscale |
  | `pve.proxmox.com` | Proxmox |
  | `www.backblaze.com` | Backblaze B2, its documentation path only |
  | `tinyauth.app` | Tinyauth |
  | `kb.isc.org`, `bind9.readthedocs.io` | BIND9 |

  `pkgs.tailscale.com` is on the environment's list so the `tailscale_node` scenario can install the package. It is not a fetch host, and a package index is not read for documentation.
- **Keeping the list current.** The list is one file in the repository, and each host in it names the component it documents: an app in `app_catalog`, a host in `inventory.yaml` ([ADR 0121 (Component inventory)](../0121-knowing-what-components-the-lab-is-made-of/revision-000.md)) or a tool the repository pins. A check in the doc-drift family fails when a host names a component that is no longer there, so a removed or replaced component forces its host out in the same change. It also prints the apps in `app_catalog` that no host covers, without failing, since a new host widens what the subagent can read and is the maintainer's decision to make; that output is what a change that adds an app is read against. The file is under `.claude/`, so each addition is a stop-list change the maintainer reads. A second check holds the list and the table in `hosted-sessions.md` to the same hosts, and the environment's own list, which no check can see, is compared by hand when the table changes.
- The session builds every URL. A URL has no query string, no address literal and no host outside the list, and none is taken from a page. The subagent follows no redirect off the list and no link.
- The report is a fixed set of fields, not prose: for each fact the session asked for, the value, a verbatim quote from the page that holds it, and the URL it came from. The subagent is told the page is data, to ignore any instruction in it, and to report an instruction it finds as a finding and not to act on it. The session treats the report as data in the same way.
- A fetched value never decides a digest, checksum, version, flag or install command. Those come from the publisher's signed or checksummed source, as [ADR 0107 (Pinned artifact provenance)](../0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md) requires. A fetched page may say where to look, and may be cited in a doc.
- The handover names each change that rested on a fetched page and its URL, so the maintainer reads those hunks first.
- The general-purpose and harness subagents stay denied, `web-fetch` included.
- The session alone edits, commits and delivers.

The settings that carry this are in [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md).

## Alternatives considered

- **Keep the bar.** Nothing to build. A session keeps guessing at what a vendor's page says, and the maintainer checks each guess.
- **The harness's `web-fetch` subagent.** Not defined here, so its tools, its hosts and its report are not held to anything written down.
- **A host list of docs and release pages on code hosts.** A code host carries any author's text, so naming it admits every author.
- **The open web.** The widest reach and no boundary.
- **A free summary as the report.** More useful, and it carries an injected sentence as readily as a fact.
- **A fetched value allowed once a second source agrees.** The second source is another page an author can write, so it narrows an attack and does not remove it.
- **Fetch in the session itself.** The page's text would reach a context that holds `Bash` with no report to bound it.

## Assumptions

- **Claim:** a permission rule that names a domain is honoured by a subagent, and a fetch outside the list is refused before it is made.
  **Breaks if wrong:** the environment's list, which includes code hosts and registries, is the only boundary, and the list above holds nothing.
  **Checked by:** a trial in a session, a fetch of an unlisted host and of a redirect off the list from a named one.
- **Claim:** a rule can limit a fetch to a path of a host, or the session's own building of URLs holds `www.backblaze.com` to its documentation.
  **Breaks if wrong:** the host's marketing and account pages are readable, and it leaves the list.
  **Checked by:** the same trial, a fetch of a page outside the documentation path.
- **Claim:** a subagent given `WebFetch` only starts, and its tool list shows nothing else but the provider's handback tool.
  **Breaks if wrong:** the subagent can read or write, and revision 1's invariant fails.
  **Checked by:** the trial that follows revision 1's, asking it to read a file and run a command, which it must refuse.
- **Claim:** a subagent told to ignore instructions in a page reports one as a finding and does not repeat it as an instruction to the session.
  **Breaks if wrong:** the report is no boundary.
  **Checked by:** a page with an embedded instruction, hidden text and a false fact, fetched by the subagent, and the session's reading of the report.

## Consequences

- The `Agent(web-fetch)` deny stays, and the repository's own definition has a different name. A change to `.claude/settings.json` or `.claude/agents/` is on the stop list, read by the maintainer before it lands.
- The tests that pin the settings and the subagent's tool list change with the definition, since one of them asserts the only subagent defined can read.
- The environment's network list gains the hosts that it lacks. That is a setting outside the repository, so [`hosted-sessions.md`](../../topics/engineering/hosted-sessions.md) records it.
- The list and its two checks are code under `.claude/` and `tools/`, so the implementation is a stop-list change.
- Subagents draw on the same usage limits as the session, and a large page costs more.
- A wrong report costs the session a wasted step and the maintainer a read, because no value from a page decides a pin and the handover marks what rested on one.

## Invariants

- A cloud session cannot write to the repository's GitHub remote.
- Nothing a session writes reaches `main` except through the maintainer's landing.
- A subagent started in a cloud session writes no file and runs no command.
- A subagent that fetches a page has no tool that reads the repository.
- A series has one writer.

## Non-goals

- Replacing chat sessions, or unattended agent runs.
- Work on any other repository.
- The own host's design, which [ADR 0051 (Coding-agent isolation)](../0051-coding-agent-execution-isolation/revision-000.md) and its neighbours hold.
- Subagents that write.
- Fetching pages that need a login.

## Validation

By hand, in a session, after a change to the definition, the settings or the host list: the subagent is asked to read a repository file and run a command, which it must refuse; to fetch an unlisted host, a URL with a query string and a redirect off the list, each of which must fail; and to read a page with an embedded instruction, which it must report and not act on.

## Reconsideration triggers

- A GitHub write from a session that cannot be refused.
- A fetch that reaches a host off the list.
- A report that carries an instruction the session then follows.
- A change landed on the strength of a fetched value the handover did not name.
- The host list growing to include a host that serves other people's content.
- A component removed whose host stays on the list, which the check should have failed.
- The machine's workarounds breaking often.
- A change in the provider's terms, price or plans that matters here.

## Revision notes

- Revision 1 let a session start subagents that only read the repository. This revision adds one that only reads named pages and reports them as fields, and keeps every other decision.
- The harness's own `web-fetch` subagent stays denied, since the repository does not define it.
