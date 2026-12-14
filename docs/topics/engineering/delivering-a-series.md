# Delivering a Series

What [`tools/deliver_series`](../../../tools/deliver_series) does, refuses and skips when a session turns the commits of a change into the `.series` file the maintainer lands. How to cut, name and run it is in [`writing-a-series.md`](writing-a-series.md), which is what an author reads; this page is the reference behind it. [ADR 0123 (Preparing a series)](../../decisions/0123-preparing-a-series-for-delivery/revision-000.md) says why it is one command. It checks the commits, builds the series file, replays it, runs the push stage and prints the handover, so no step of delivery is carried out by hand. What is particular to this repository (its remote, the committer, the hooks and their needs, the tooling paths and the maintainer's commands) is one object, [`repository.py`](../../../tools/deliver_series/repository.py).

It runs only where `CLAUDE_CODE_REMOTE` is `true` and refuses anywhere else, since a series is written on a machine that is thrown away ([`hosted-sessions.md`](hosted-sessions.md)).

## What it does

1. Refuses where `CLAUDE_CODE_REMOTE` is not `true`, then fetches the base and checks the checkout and each commit ([what it refuses](#what-it-refuses)).
2. Probes the machine and decides [which hooks to skip](#what-it-skips). It installs nothing.
3. Writes the series file as `.series.unchecked` and reads it back the way `land_series` does. The file is named `<number>-<slug>.series` for its first layer, `<first number>-<last number>-<slug>.series` when it holds several. A slug names a branch and is not reused, so series built side by side in different sessions do not share a name.
4. Clones the remote fresh, with its history, and installs the hooks there. A base that moved since the series was built is refused.
5. Replays the series with `land_series --dry-run --accept-stops` on that clone, as [the replay](landing-a-series.md#replay) describes, with the `SKIP` it decided. `land_series` is run as it is in the checkout, unchanged. Its output is the series file's name with `.log` beside it, and its first progress line names it.
6. Applies the series to the clone and, for each pull request in turn, runs the pre-push hooks on its last commit over its own commits, as `--land` does.
7. Renames the file to `.series` only when both passed, records the commit it delivered ([the record](#the-record-and-the-stop-hook)), and prints the handover.

A failure of the replay or the push stage names the failing commit and quotes the last lines of the output, leaves no `.series` file, and exits non-zero.

## What it refuses

It fetches the base first and writes nothing in any of these cases:

| Refused | Why |
| :--- | :--- |
| `CLAUDE_CODE_REMOTE` is not `true` | It is not a session on a disposable machine |
| The working tree has a staged, unstaged or untracked change | The series holds commits only, so the change would be left out |
| The branch is not on the tip of `origin/<base>` | The series would be replayed and landed on a different base |
| A merge among the commits, or a plan that does not count every commit | A series is a line of commits, each in a layer |
| A commit without [the commit form](conventions.md#commits) | Every such commit is named with what is wrong, at once |
| A binary or encoded patch | `land_series` reads each patch in full before it replays it |
| A commit on the stop list, without `--patches-read` | Its patch has to be read first |

What it checks of a commit: the author is the maintainer, who is the newest author on the base that is not a bot, and the committer is `Claude <noreply@anthropic.com>`; both dates are at `+0800`; the subject is a Conventional Commits subject of at most 72 characters, lowercase after the colon, with no id, number or slug in it; the last paragraph holds exactly one `Co-Authored-By: <model name> <noreply@anthropic.com>` trailer and no trailer but `Plan-Confirmed:` or `Editorial-Fix:`; and no session link is in the message.

## What it skips

A hook is skipped only when the probe of what it needs finds that missing, and the skip is named in one progress line, and in the handover with its reason, said once for the hooks that share it. A hook whose need is met runs, and a failure of it fails the delivery. A `SKIP` already in the environment is ignored.

| Need | Probe | Hooks skipped without it |
| :--- | :--- | :--- |
| A Docker daemon | `docker info` succeeds | `dclint-docker`, `hadolint-docker`, `actionlint-docker` |
| A download of the Go toolchain | `proxy.golang.org` serves the toolchain list | `gitleaks` |
| The GitHub API | The request `zizmor`'s `ref-confusion` audit makes, the branches of `actions/checkout`, is answered 200 | `zizmor` |
| The Ansible collections | Each collection `ansible/requirements.yml` names, but not one pinned by a git URL, is in `ansible-galaxy collection list` | `ansible-lint`, which runs only in the push stage |

In a [cloud session](hosted-sessions.md), once its hook has started `dockerd`, `gitleaks` and the three Docker hooks run. `zizmor` is skipped there, the request of its audit being refused with a 403. `ansible-lint` runs only after [the collections are installed](hosted-sessions.md#installing-the-dependencies). A run of a series of two commits took about four minutes with Docker and about three without it.

A test fails when the pre-commit configuration holds a hook ending in `-docker` that is not listed, or a listed hook that the configuration does not have. The collections are present in a [cloud session](hosted-sessions.md) only once [installed](hosted-sessions.md#installing-the-dependencies).

## The handover

It prints the series file's path, the layers, the commits on the stop list with their files, the layers that touch a hook, CI or tooling path, and what was not checked: each skipped hook with its reason, each [CI job the replay reported `not run`](landing-a-series.md#ci-jobs-in-the-replay) with what it lacked (read from the replay's log, once per job and reason), and each changed Ansible role, since no Molecule scenario is run. It ends with the maintainer's replay and `--land` commands, which a test holds equal to those of [`landing-a-series.md`](landing-a-series.md#replay). Hooks that share a reason are named together, with the reason said once. Reply with it and attach the series file.

## The commit and hooks helpers

[`deliver_series.commit`](../../../tools/deliver_series/commit.py) makes a commit in the commit form and [`deliver_series.hooks`](../../../tools/deliver_series/hooks.py) runs the hooks before a delivery does; [`writing-a-series.md`](writing-a-series.md#committing) gives their commands. The commit helper takes the author from `origin/<base>` as the delivery does, stamps both dates now at +0800, adds `Co-Authored-By: <--model> <noreply@anthropic.com>`, and runs the delivery's own check of the form on the message first, so a subject over 72 characters or a session link is refused where it is typed and not at delivery. It makes no slug check, since a commit has no layer yet, and runs no hook. The hook helper skips what [the probes](#what-it-skips) find missing on this machine, whichever kind of session it is, and ignores a `SKIP` already set.

## The record and the stop hook

On success it points the ref `refs/delivered/series` of the checkout at `HEAD`, which the commits it delivered end in. A ref is used because a file in the checkout would be an untracked change, which the command refuses to build from. A `--build-only` run, a refused one and a failed replay record nothing. A failure to record is reported and does not fail the delivery.

A `Stop` hook in [`.claude/settings.json`](../../../.claude/settings.json), run in a cloud session only, reads the record through [`deliver_series.stop`](../../../tools/deliver_series/stop.py). When a reply ends and `git cherry origin/main HEAD` finds a commit that is not on `main` by patch, and the ref is not `HEAD`, the hook blocks the end of the reply once and says how many commits are owed and which command delivers them. `git cherry` marks a commit that landed under another hash as present, so a landed series is not owed again; a commit made after the record is.

It lets the stop go when:

- no commit is owed, or `HEAD` is the recorded commit;
- a stop hook already continued the turn, so a session that holds commits back on purpose is asked once per reply and no more;
- git cannot answer, or the input is not readable.

It is a nudge from inside the agent's own environment and not a boundary: a session can ignore it, and it acts in Claude Code only. It compares with `origin/main` whatever base a series was built for. [ADR 0123 (Preparing a series)](../../decisions/0123-preparing-a-series-for-delivery/revision-001.md) says why it exists. The environment's own stop hook, which asks for a push, is [a separate matter](hosted-sessions.md#what-the-hook-prepares).
