# Working in a Claude Code Cloud Session

A [cloud session](https://code.claude.com/docs/en/claude-code-on-the-web) is a disposable virtual machine with a fresh clone of the repository, in which Docker runs. This page says what it needs, what the repository gives it and how it differs from CI, which stays the authority. A session delivers a change as every other one does ([`writing-a-series.md`](writing-a-series.md)). [ADR 0122 (Where coding-agent work runs)](../../decisions/0122-where-coding-agent-work-is-built-and-tried/revision-000.md) says why sessions are used this way.

## Starting a task and handing it over

The session's clone can be behind `main`, for one when a series lands after the session starts. [The rules for a coding agent](../../../AGENTS.md#rules-for-a-coding-agent) have a session fetch before it reads the task. The maintainer cannot reach the machine's files, so the session builds the `.series` file with [`deliver_series`](writing-a-series.md#running-it), outside the checkout, where it is not left as an untracked file, and attaches it to its reply.

A session takes one task, and a series has one writer: stop one session before another changes what it was working on. What it reports as verified is kept apart from what it assumed, and CI is the authority.

## Settings outside the repository

These are set on the account and the [cloud environment](https://code.claude.com/docs/en/cloud-environments), and no file here can set them.

- **Network access** is Custom, keeping the default list, with `pkg-containers.githubusercontent.com` (where `ghcr.io` serves image layers), `galaxy.ansible.com` and `pkgs.tailscale.com` (the `tailscale_node` scenario installs the package from it) added.
- **Setup script** and **environment variables** are empty.
- **GitHub** is connected without the Claude GitHub App on the repository, and not with `/web-setup`, which sends the local `gh` token.
- No connectors, no scheduled or triggered sessions, and one repository to a session: with several, the repository's settings and hooks are not read.
- Sessions are kept private.
- After a change to the GitHub connection or the environment, try a branch, a pull request, a commit and a `git push` again on a scratch repository connected the same way; each must be refused.

## What the repository sets

[`.claude/settings.json`](../../../.claude/settings.json) applies to Claude Code wherever it opens the repository, a clone on one's own machine included. A change to it is on [the stop list](writing-a-series.md#the-stop-list).

| Setting | Effect |
| :--- | :--- |
| `attribution.sessionUrl` is `false` | No session link in a commit or pull request, as [the commit form](conventions.md#commits) asks |
| The subagents the harness offers are denied (`general-purpose`, `Explore`, `Plan` and `web-fetch`), and nesting is set to one layer | A session starts only the subagents [`.claude/agents/`](../../../.claude/agents/repo-reader.md) defines, and they start none ([read-only subagents](#read-only-subagents)) |
| `git push` and `gh` are denied | The commands a session would reach the remote with are refused |
| The `github` and `claude-code-remote` MCP servers are denied | Their tools, which write to GitHub or start and schedule sessions, are not offered; reading GitHub through them goes too |
| A `SessionStart` hook | Prepares Docker, in a cloud session only |
| A `Stop` hook | Asks once, when a reply ends, for a delivery of commits no series was recorded for ([the record and the stop hook](delivering-a-series.md#the-record-and-the-stop-hook)) |

A deny rule matches the command as written, so it guides a session and is [not a security boundary](https://code.claude.com/docs/en/permissions): `git -C . push` is not matched. A server is denied by name, so one that is added or renamed is not covered.

## Read-only subagents

`repo-reader` has the tools `Read`, `Grep` and `Glob` and nothing else, so it writes no file and runs no command. `Explore` and `Plan` are denied because they carry `Bash`, `general-purpose` because it carries every tool, and `web-fetch` because it carries `WebFetch`, which reads pages outside the repository and returns their text to the session, and [ADR 0122 (Where coding-agent work runs)](../../decisions/0122-where-coding-agent-work-is-built-and-tried/revision-001.md) allows only subagents that read the repository. A session uses it for work that edits nothing: sweeps for a term, comparing the `allowed_paths` of building projects, stale docs after a supersession, an independent read of a finished series against its acceptance criteria, and a check log saved to a file. Each claim in its report cites a file and line, and the session checks one before relying on it or passing it on, and says in its handover which findings came from a subagent. A running subagent also lists `SubagentHandback`, which its definition does not name, and its three tools take an optional `_host` parameter that selects an attached machine, of which a session has none. A subagent's requests count toward the account's usage limits. The session alone edits, commits and delivers.

The deny rules name the harness's subagents because the provider documents the deny form of the `Agent(name)` rule and not an allow form. A subagent added at the user level or by a plugin is not denied, so a session started with one is not covered by this page.

## What the hook prepares

[`cloud_session.prepare`](../../../tools/cloud_session/prepare.py) runs when a session starts or resumes. The session's first reply waits for it, and its report is in the session's context. A step that fails is named there, and the session starts all the same. It changes the session's machine and one ref of its checkout.

- Where the machine uses cgroup v1, which the systemd in current Ubuntu images cannot start on, `dockerd` runs in its own mount namespace with cgroup2 on `/sys/fs/cgroup`. The machine's own mounts stay.
- Outbound HTTPS is signed by the environment's certificate authorities, so [`runc_ca.py`](../../../tools/cloud_session/runc_ca.py) is installed as dockerd's runtime and adds them to each container.
- The daemon pulls through `mirror.gcr.io`: the hook writes the machine's `daemon.json` with it, or adds it to the file the machine has, unless that file names mirrors already or is not a JSON object. A daemon already running reads the file at its next start. The same wrapper writes the machine's `registry-mirrors` into the `daemon.json` of a container that holds a `dockerd`, such as a scenario's instance, unless that file names mirrors of its own, so the daemons inside a scenario pull through the mirror too.
- The `localtest.me` names the Molecule scenarios use resolve to `127.0.0.1` and bypass the proxy.
- The apt traffic of the containers goes through a caching proxy, [`apt_proxy.py`](../../../tools/cloud_session/apt_proxy.py): a Squid container in intercept mode and one `iptables` redirect of the containers' port-80 traffic to public addresses, with [its configuration](../../../tools/cloud_session/apt_proxy.squid.conf) stored in the repository. No image, scenario or Molecule file changes. Only the Ubuntu archive is stored, a package once and the lists revalidated on each request. The session's HTTPS traffic, including Docker's and Tailscale's apt repositories, is not seen by it. The cache starts empty in a new session, so the first fetch of a file is as slow as it was, and a session whose downloads stall at random stalls on it too. The redirect is removed whenever the proxy does not answer. `python3 -m cloud_session.apt_proxy off` removes it and the container.
- The checkout's remote-tracking ref of its branch, `origin/<branch>`, is dropped when `origin` has no such branch, which a session never pushes ([`AGENTS.md`](../../../AGENTS.md#rules-for-a-coding-agent)). The environment's stop hook counts the commits above that ref and asks for a push each time a reply ends, so a ref left at the session's first commit makes it ask for all of the session's work, landed work included. A branch `origin` has, or an `origin` that cannot be reached, keeps the ref.

`dockerd` logs to `/var/log/cloud-session-dockerd.log`. To run the preparation again, from the repository root, which leaves a running daemon alone:

```bash
(cd tools && python3 -m cloud_session.prepare)
```

Run this way it cannot set the proxy exceptions of later commands and says so.

## Running Molecule

The dependencies are not installed by the hook. In each new session, from the repository root:

```bash
uv sync --locked --group dev
```

```bash
(cd ansible && uv run ansible-galaxy collection install -r requirements.yml)
```

```bash
(cd ansible && uv run ansible-galaxy collection install -r roles/molecule_helpers/requirements.yml)
```

```bash
# paste alone; it waits for the role's name
read -r -p 'role: ' role
```

Before a change is delivered, every scenario of the role, which also checks [its coverage floor](../testing/molecule-testing.md#coverage):

```bash
(cd ansible && uv run ./scripts/molecule-test-all.sh "$role")
```

One scenario while working on it. It does not check the coverage floor, so a delivery that rests on it says so:

```bash
(cd "ansible/roles/$role" && uv run molecule test -s default)
```

[`molecule-testing.md`](../testing/molecule-testing.md) lists the scenarios.

Not every role has been run in a session. Scenarios of `compose`, `bind9`, `caddy`, `compose_app`, `docker`, `secrets`, `host_hardening` and `apt` have passed there. `molecule-test-all.sh -j 4` has run `compose`, and `compose_app`, `bind9` and `caddy` together, and every scenario passed. The [Mermaid render check](../documentation/doc-checks.md#mermaid-render-check) has not been tried there.

## Where it differs from CI

- Only the `hugetlb` controller is offered under that cgroup2 mount, so containers get no memory or CPU limits.
- Test containers trust the environment's certificate authorities. Containers started by a daemon inside a scenario are not given them.
- The session's kernel has no IPv6 (`/proc/net/if_inet6` is missing), so a container that binds an IPv6 address exits with `Address family not supported by protocol` and restarts in a loop. Each scenario below fails on it and passes once the container binds IPv4 only. They are the scenarios whose files name lldap or the docker-socket-proxy and that fail; the others of those, among them `backup_agent/no_stop_apps`, `step_ca_cert/renewal_timing` and `step_ca_cert/signal_chown`, pass.
  - lldap binds `[::]`. `LLDAP_LDAP_HOST` and `LLDAP_HTTP_HOST` set to `0.0.0.0` in its environment lets it start, in the file that starts it:
    - `step_ca_cert/default` fails `idempotence`: Compose reports a change in "Deploy with Docker Compose (lldap)" and the two restart-debt tasks of the `compose` role on each run. The file is `docker/lldap/configs/env.j2`.
    - `lldap_bootstrap/default` and `tinyauth/default` fail `converge`, since `lldap-test` is not running when they wait for its web UI. The file is `roles/molecule_helpers/tasks/start_lldap_test_target.yaml`.
    - `tinyauth_ca_trust/default` fails `prepare` the same way. Its own `prepare.yml` starts `lldap-test`, not the helper.
  - The `docker-socket-proxy` container binds `:::2375`. `DISABLE_IPV6: "1"` in its environment lets it start:
    - `backup_agent/default` fails `idempotence`: Compose reports a change in "Deploy backup-agent" each run because it starts the restarting proxy again. The file is `templates/compose.yaml.j2`.
    - `backup_agent/docker_api_rules` fails `converge`, since the proxy never answers its ping. The file is `molecule/docker_api_rules/converge.yml`.
- The kernel is booted with `ipv6.disable=1`, so `/proc/sys/net/ipv6` is missing and `sysctl` on a `net.ipv6.*` key exits 1 with `cannot stat`. `tailscale_node/default`, `client_node` and `drift` set or read `net.ipv6.conf.all.forwarding` (`tasks/forwarding.yaml`, `handlers/main.yaml`, and the `prepare.yml` and `verify.yml` of the scenarios), and each passes once the key is left out of those files. `tailscale_node/no_key` also passes with the key left out.
- `hadolint-docker` runs an untagged image, and a cached copy can differ from the one CI pulls.
- `zizmor` can fail with a 401 or 403 when its `ref-confusion` audit lists another repository's branches. [`deliver_series`](delivering-a-series.md#what-it-skips) probes that request and skips the hook when it is refused.

None of what the hook does is a documented feature of the environment, so an update to it can break any of it.
