# Landing a Patch Series

How a series of patches reaches `main` as pull requests with [`tools/land_series`](../../../tools/land_series), the maintainer-run tool [ADR 0112 (Landing a patch series)](../../decisions/0112-landing-a-series-of-dependent-changes-on-main/revision-004.md) describes. It replays the series, keeps each pull request as a local branch for review, then pushes, waits on and merges them one at a time under the maintainer's own `gh` login. A session that writes a series never holds a credential for it.

Run it from `tools/` in a clone of the repository, with `gh` logged in as a user who can bypass the `main-review` ruleset ([`branching.md`](branching.md#the-rulesets)):

```bash
cd tools
uv run python -m land_series          # replay, check, keep branches
```

```bash
uv run python -m land_series --land   # ask, push, open, wait, confirm, merge, delete the file
```

`--land` replays the series first when its branches are not already kept as built, so the first command is only for reading the branches before landing, and `--land` alone does both. [Landing](#landing) says what it asks.

With no file named, the tool takes the series file in the directory the clone is set to download them to ([once per clone](#settings-a-clone-keeps)); with several there, it lists them and asks which to land, by number or `all`. With no `--repo`, it works in the clone the current directory is in.

```mermaid
flowchart TD
    file[".series file"] --> replay["replay: apply and check each commit"]
    replay --> branches["local series/slug branches"]
    branches --> review["you review each pull request's branch"]
    review --> land["push, open, wait for checks"]
    land --> confirm["you confirm"]
    confirm --> merge["merge, then the next pull request"]
```

## The input

One plain-text `.series` file, or several: the tool takes more than one and reads them as one series.

- A **manifest**: one line per patch, `<id> <slug>`, then a blank line. The id is four digits and a letter (`0007a`).
- Optionally, in the manifest, a `# base: <branch>` comment line (`# base: develop`) naming the branch the series lands on, so the choice travels with the file. `--base` overrides it, files that name different bases are refused, and a series with neither lands on `main`. [`branching.md`](branching.md#choosing-the-branch-for-a-change) says which branch a change belongs on; the maintainer runs the command, so the choice stays theirs.
- Optionally, a `# after: <slug>` comment line naming a pull request of another series that this one is built on ([following another series](#following-another-series)).
- Optionally, in the manifest, a `# title <number>: <subject>` comment line (`# title 0004: feat(tofu): declare the production gateway`) naming the title of the pull request with that number, as [ADR 0118 (Layer pull request title)](../../decisions/0118-the-title-of-a-layers-pull-request/revision-000.md) decides. The title is a subject of the usual form ([`conventions.md`](conventions.md#commits)), so it is refused when it is longer than 72 characters or is not one, when the manifest lists no such number, and when a number is given two titles, in one file or in two. A layer with no title line is titled by its first commit's subject.
- Then the patches, a single mbox of `git format-patch` messages in the manifest's order. Write them as plain `git format-patch` output: ordinary `diff --git` headers, readable paths, and no encoded or binary bodies, so each patch can be read in full before it is replayed, which the stop list below relies on.

For example, two commits in one pull request:

```text
0004a gateway-vm
0004b gateway-vm
# title 0004: feat(tofu): declare the production gateway

From 1a2b3c4... Mon Sep 17 00:00:00 2001
...
```

A session that writes a series starts numbering at `0001a` on a fresh checkout of `main`; files attached to it are the only sign of work not yet merged.

A number is a pull request and each letter is a commit in it. Commits that share a number share a slug, and a slug belongs to one number; the tool refuses anything else. Pull requests land in number order. A slug is lowercase kebab-case, and `main`, `maintenance` and `develop` are refused. A slug is not reused from an earlier series: it is the name of the pull request's branch. Keep a pull request to a few commits that each stand alone: a squash would lose each change's blame, and a long list is noise. [Cutting a series](writing-a-series.md#cutting-a-series) says what is a commit and what is a layer, and [Naming a layer](writing-a-series.md#naming-a-layer) its slug and its title.

A fix to a layer that has landed is a new commit with the next letter, or a new number. A file that repeats earlier layers unchanged is fine, since a commit already in the base is skipped, so a follow-up file can hold only the new commits.

## Replay

The replay applies the series on a scratch worktree of `origin/main` (fetched first; `--no-fetch` skips it), one `git am` per commit with every hook off, so a patch is applied as written. It first applies every commit with nothing run, so one that does not apply stops the run at once and [the stop list](#the-stop-list) is asked about once. It then applies them again and runs the checks that need no Docker after each commit ([`checks-without-docker.md`](checks-without-docker.md)). The project scope check runs with its base set to the state before the layer's pull request: the tip of the pull request before it in the run, or `origin/main` for the first one applied. A layer can therefore use a widening made by an earlier pull request of the same run, and fails if the widening is in its own pull request or missing, before a pull request exists. `--check COMMAND` can name that commit as `{pull_base}`. `--check COMMAND` adds a check. Before it applies anything the replay checks that git has a committer identity, and stops naming what is missing. The generated views are not committed, so a patch holds none of them ([`pre-commit.md`](pre-commit.md#applying-patches-with-git-am)). The replay and the branches it keeps leave the clone's working tree alone, so a series that changes `tools/land_series` lands like any other: the tool in use is the clone's own and changes only when the clone is updated after the merge, which [`--land` does as its last step](#after-the-last-merge).

- After each commit, `pre-commit run --from-ref HEAD^ --to-ref HEAD` runs the pre-commit-stage hooks over the files that commit changes, so a hook with a `files` filter sees what a commit would show it, and the hooks that always run (`check-doc-drift`, `check-moved-files`, `check-command-blocks` and the like) still look at the whole tree. A commit of seven files took about 7 seconds where a run over every file took about 18, with `zizmor` skipped and the images cached. A pull request of a single commit skips it, since the hooks over every file run next on that same commit (the line says so); a pull request of several commits runs it after each.
- Once per pull request, after the checks of its last commit, the replay runs `pre-commit run --all-files` after the secret scan and before the CI jobs and the unit tests, cheapest first so that a failure shows soonest, as CI's `pre-commit-checks` does, so a hook whose `files` filter missed a file that only the whole pull request changes is caught here and not by CI. It has no filter and no gate. The Python unit tests run last (`pytest ansible/tests/ tools/tests/`, whole, where CI runs the same files as [shards](ci/pipeline.md#sharded-unit-tests)) when CI would start that job: some file matching the `python_unit_tests` filter in `.github/detect-changes-filters.yml` changed for real between the pull request's base (the `{pull_base}` above) and its last commit, which [`ci.scope.filter_scope`](../../../tools/ci/scope/filter_scope.py) decides with the same no-op rule as `detect-changes`. A failure names the pull request's last commit and quotes the output; a pull request that does not need them says so in the progress lines. `--check COMMAND` replaces the default checks, these tests and [the CI jobs below](#ci-jobs-in-the-replay) with it. The replay is the commit stage: what committing each patch with the hooks installed would run, and `git am` runs no hook, so `pre-commit` is run for it. The pre-push hooks belong to [the push](#landing), not to the replay.
- A check of the default set that already passed on the same state is remembered and not run again, so a replay that failed at the third layer does not redo the two before it, and a delivery redone after a fix redoes only what the fix changed. A pass is kept on this machine under `~/.cache/homelab/land-series/passed` (`$XDG_CACHE_HOME` when set), outside any clone, so the delivery's fresh clone shares it. Its key is a hash of the pull request's commits up to the one checked (their trees and messages, not their ids, which `git am` makes anew each run), the trees of the commit before it and of the pull request's base, the command and the hooks in `SKIP`. A tip check reads every commit of the pull request, so the same final tree reached by other commits is another state. Only a pass is kept: a failure, a job that was `not run` and every `release-checksums` run, which asks the publishers now, are run again, and so is any check after a week, and a pass that old is deleted whenever a new one is recorded. The progress line reads `remembered: it passed on this state 3m ago` and counts as a pass. `--fresh` believes none, and `--check` replaces the default set and remembers nothing. A pass is a claim this machine made about its own run, so a series file carries none: the maintainer's replay runs everything once.
- A commit already in the base, matched by author time and subject, is skipped. A pull request with only some of its commits in the base is refused.
- `--ci-only` is for a machine that cannot run the checks, [a VM built for the run](landing-from-a-vm.md). It keeps the project scope check after each commit, run in the `land` dependency group (`pyyaml` and `requests`), and drops every other check, the checks once per pull request, the memory of passes and the pre-push hooks. The stop list is still asked and `--land` still waits for the pull request's required checks before each merge, so CI is the gate. It is not taken with `--check`.
- `--dry-run` stops there and leaves nothing behind.

### CI jobs in the replay

The same once-per-pull-request step runs five CI jobs, `secret-scan` before the hooks and the other four before the unit tests, whose failures were found only by CI. Four run when their `.github/detect-changes-filters.yml` filter is true for the pull request, which [`ci.scope.filter_scope`](../../../tools/ci/scope/filter_scope.py) decides as it does for the unit tests: `shell-tests` (`shell_tests`), `doc-site` (`doc_site`), `mermaid-check` (`mermaid_check`) and `release-checksums` (`release_checksums`). The fifth, `secret-scan`, has no filter, since CI runs it on every pull request: gitleaks over every commit from the pull request's base to its last commit, as [`pre-commit-checks`](../security/policy/security-scanning.md#secret-scanning-on-pull-requests) does. The `gitleaks` pre-commit hook scans only what is staged, which a replay never has, so this is the replay's only secret scan. `deploy-ordering-check` is left to CI: it runs the real playbooks under `sudo` against a CI host, which a workstation cannot stand in for. [`land_series.jobs`](../../../tools/land_series/jobs.py) holds their commands, the same as the workflow's.

A job needs things a machine may lack, so each one checks for them first. One that finds a need missing prints `unavailable: <what>` and exits 75; the replay then says `not run: <job>: <what>` in its progress lines and goes on, and does not count the job as passed. A failure of the job itself stops the replay at the pull request's last commit, as a failed unit test does.

| Job | What it needs | Unavailable when |
| :--- | :--- | :--- |
| `shell-tests` | git and GitHub, for the pinned Bats clones, kept in `~/.cache/homelab/bats`; GNU `parallel` is not needed, but with it the files run one per core, as in CI (about 35 s against 2 minutes on 4 cores) | the clones cannot be fetched |
| `doc-site` | Google Chrome, which the layout check starts | none is installed |
| `mermaid-check` | Docker, which runs the pinned mermaid-cli image over every Mermaid block | Docker is not installed or cannot run the image |
| `release-checksums` | the maintainer's GitHub login, for `gh attestation verify` | in a hosted session, or with neither `GH_TOKEN` nor `gh auth token` |
| `secret-scan` | the gitleaks build the `gitleaks` hook's environment compiled, found in pre-commit's cache | the hook environments are not installed, as when a delivery skipped `gitleaks` for want of a Go download |

The token is handed to the checks through their environment and never their arguments.

### The stop list

A commit that changes code a hook, the checks or Claude Code run on this machine is on the stop list; [`writing-a-series.md`](writing-a-series.md#the-stop-list) says which paths, and why. The paths come from the commit `git am` makes, with every hook off, not from the patch text, so no way of writing a patch hides one, and every commit is applied before anything is asked, since applying runs nothing it adds.

The replay lists those commits together, each with its files, their added and removed line counts, and what runs them: hooks, configuration and dependencies; CI workflows and actions; coding agent settings and hooks; tool tests; tools code. It then asks once for the whole series:

- `yes` runs the checks, with no further stop.
- `v` opens the diff of the listed files, and no others, in `less`. `q` returns to the prompt with the terminal as it was. Without `less`, or with `TERM=dumb`, the diff is printed.
- Anything else stops the run. With no terminal it stops and names the commits and files.

`--accept-stops` prints the same list and replays without asking. It is taken only with `--dry-run`, and is for a machine that is thrown away and holds no credential, such as the one a series is written on ([writing a series](writing-a-series.md)). The tool cannot tell what machine it is on: `--dry-run` limits what the run keeps, not what the series' code can do while it runs, so the flag is not for the maintainer's own.

A control or format character in a subject, a file name or a diff is shown as an escape, such as `\x1b`, so a patch cannot hide or rewrite what is on screen.

Otherwise the replay keeps each pull request as the local branch `series/<slug>`, the first on the base and each next on the last commit of the one before. Next to the git directory, in `land-series/<slug>.json`, it records the first and last commit and a hash of the patches the branch was built from. Review the branches as any other.

A branch kept by an earlier run is replaced when its record still matches; one that has changed, or that is checked out, makes the run stop before it changes anything. Switch to another branch first. A branch another series kept stops the run too, unless `--take-over SLUG` names it ([several series](#several-series-at-once)).

## Settings a clone keeps

Set once in the clone, read from its own git config only (`--local`), and overridden by a flag:

```bash
git config --local land-series.dir ~/Downloads
```

`land-series.dir` is the directory the series files are downloaded to, with a leading `~` expanded. `--dir DIR` overrides it, and naming a file on the command line, with or without a `~`, bypasses it. With no terminal to ask on, a directory that holds several series files is an error that names them.

```bash
git config --local land-series.fast-forward false
```

```bash
git config --local land-series.review-command lazygit
```

`land-series.review-command` is the command the review question can open on a pull request's branch, with `{branch}` and `{base}` in its words standing for the branch and the commit it was built on (`git log -p {base}..{branch}`, say). It runs in the clone, on your terminal, when you answer `r` to the question; unset, the question prints the `git log -p` command that shows the same.

`land-series.fast-forward` set to `false` stops [the move of the local branch](#after-the-last-merge) after a landing; it is on when unset. There is no flag for it.

## Landing

`--land` first replays the series when a pull request still to land has no kept branch that is exactly what the tool built from its patches (the [replay](#replay) and its stop list, as without `--land`), and keeps the branches. A series replayed beforehand is not replayed again, nor is one a landing stopped on.

It then asks about each pull request that has not been approved yet, one after another and before anything is pushed or fetched for the landing: the pull request's title, its branch, the [advice](#advice-on-a-review) on it, and `Review it (r opens the review command), then type 'yes' to push`. Anything but `yes` stops the run with nothing pushed, the branches as built, and the question asked again next time. An approval is recorded against the branch's patches, so a run that stops later (a failed check, a refused merge) does not ask again, and a branch rebuilt from other patches is asked about again. A base that moves while landing rebuilds the branches but does not ask again, since the patches are the ones approved. `--yes` asks neither this question nor the merge question, and with no terminal a run that has not been told `--yes` stops here. A series that is waiting on [another](#following-another-series) is asked about first, and then waits.

Before it fetches or pushes anything it runs `gh auth status`, so a `gh` that is missing or logged out stops the run with that said, not at the first pull request. For each pull request in turn it:

1. Refuses a branch whose tip is not the recorded commit, one built from other patches than the file's, or one built on a tree other than the base's now. If the base moved only because the pull request before it just merged, the commits are moved onto its tip with the same trees, authors, dates and messages. Otherwise something else was merged to the base while the series waited. If the change still applies, `--land` [rebuilds](#when-the-base-moves) what is left on the new base and goes on; if it conflicts, or with `--no-rebuild`, it stops, says which, and the replay is run again.
2. Runs the pre-push hooks, then pushes the branch (the branch name is the slug) and opens the pull request, or reuses one from that branch of this repository that is already at the same commit; a pull request from a fork's branch of the same name is ignored. The title is the one the manifest names, or else the first commit's subject; the body is the commit's body, or a list of the subjects for several. A pull request that is already open and has another title than the file's is given the file's, whether or not its branch changed.
3. Waits for every check the rulesets require on the base branch, read once with `gh api` before the first push. A required check that is not reported yet, such as `matrix-jobs-gate`, which only starts once the matrix jobs have finished, is waited for rather than counted as passed; a skipped one counts as passed; one that fails stops the run, with [what its job printed](#what-a-failed-check-shows) under the check's name. After about 90 minutes it gives up and names what is still missing. This is CI and can take several minutes.
4. Prints the pull request's address and asks for confirmation. `--yes` confirms every merge in the run; with no terminal and no `--yes` it stops and leaves the pull request open, and running `--land` again picks up from it.
5. Merges it with `gh pr merge --admin --merge`, naming the pushed commit so a branch that moved after the checks is not merged, deletes the remote branch and the kept one, and fetches. A fetch that loses a race with another is retried; the merge is already recorded. If GitHub refuses the merge, the run stops with GitHub's reason (an unreported required check, say), the pull request is left open and listed as such, and running `--land` again continues from it.

The pre-push hooks are what `git push` would run: `pre-commit run --hook-stage pre-push --from-ref <the commit before the pull request> --to-ref HEAD`, in a scratch worktree of the commit about to be pushed, so they test that commit and not this clone's working tree. The base is the branch's tip as just fetched, which holds the pull requests before it. `check-doc-change-push` judges against that same commit, whichever branch the series lands on, because the tool names it in `CHECK_DOC_CHANGE_BASE`; a push made by hand takes the default branch. They run once per push, so not for a branch already at the kept commit, and whether or not the `pre-push` git hook is installed; `SKIP` skips hooks as it does in the replay. The push itself then runs with every hook off, so none runs twice. A hook that fails stops the run before that pull request is pushed, and the pull requests before it stay merged, as a failed push would leave them; fix the cause and run `--land` again, or rebuild the branches with a replay if the fix changes the series. `ansible-lint` is one of them, and runs only when the pull request touches what its `files` pattern matches.

Once every pull request has merged, or is already in the base, `--land` deletes the series files; `--keep` leaves them. A run that stops, or leaves a pull request open, keeps them, since running it again reads them. A file whose content changed while the run was waiting is kept too. A file that cannot be deleted is named and does not fail the run. A commit counts as in the base by its author time and subject, not its content, so give an edited commit a new date or subject before landing it again.

Each pull request becomes a merge commit, so one reverts alone. A merge to `main` is a deploy ([`branching.md`](branching.md)).

### When the base moves

Another pull request, a Renovate promote or a landing from another clone can merge while a series waits on CI. The kept branches were checked on the old base, so they cannot be pushed as they are. When the change still applies to the new base, `--land` runs a replay of what is left on it, which keeps new branches and runs every check again, on the state that will merge, then goes on from the pull request it stopped at. The replay asks the stop list again, as any replay does, and a pull request already open from the old branch is updated with the rebuilt one. A pass remembered from the old base does not apply, since the base's tree is part of its key. It rebuilds twice at most in one run, because a base that keeps moving is better looked at, and says `moved while the series was landing` each time. `--no-rebuild` stops at the first, as `--land` did before.

### After the last merge

Once everything has merged and the series files are dealt with, the local branch the series landed on (`main`, or the `--base` branch) is moved up to its `origin` branch, which the run fetched, so the next branch is cut from the merged state. It happens only for a `--land` that merged at least one pull request and ended with status 0, and only when it loses nothing:

| The local branch is | The tool |
| :--- | :--- |
| Absent, already at `origin`, or the setting is `false` | Does nothing and says nothing |
| Ahead of `origin` or diverged | Leaves it and says it has commits `origin` lacks |
| Checked out in a worktree with changes to tracked files | Leaves it and names the worktree and `git merge --ff-only` |
| Checked out in a worktree with none | Runs `git merge --ff-only` there, so the clone's `post-merge` hook runs as it does for a pull |
| Checked out nowhere | Moves the ref only; no working tree is touched |

A refusal by git is said with git's reason and does not change the exit status.

`--base develop`, or `# base: develop` in the series file, lands on `origin/develop` instead of `origin/main`; the replay, the kept branches and the merges all use that base.

## Failures and the network

Every `git` and `gh` call goes through one runner (`tools/land_series/run.py`) that tells three failures apart: the program is not installed, it ran past its time limit (2 minutes for `gh`, 5 for the `git` calls that reach the remote) and was stopped, or it exited non-zero. Calls that only read (`pr list`, `api`, `ls-remote`) are tried up to three times, after 2 and then 4 seconds, when the failure is a timeout or reads like a dropped connection (a 502, 503 or 504, a reset, a DNS failure); the wait for checks treats a poll that failed that way as missed and takes the next one, and gives up after three in a row. A failure of any other kind is not repeated, and nothing that changes something (`push`, `pr create`, `pr edit`, `pr merge`) is ever repeated by the tool itself.

## Progress and results

Progress goes to stderr, grouped under the commit or pull request it concerns: each check is one line with a ✓ or ✗ and its time, a commit shown in a command is cut to ten characters, a check CI would not run is marked `-` with the reason, and a job that could not run is marked `!` and not counted as passed. The pull request's address is shown once it exists, and a replay ends with the time it took. Colour is used only on a terminal with `NO_COLOR` unset. On a terminal, a live block under it shows the last lines the running check printed (the replay) or the required checks that have not passed yet (the wait for CI), and is erased when that step ends, so each leaves one line behind. A failed check prints its output in full as before. Nothing is drawn when stderr is not a terminal or `TERM` is `dumb`; a pipe or a log file gets the progress lines alone. The run ends with one line per pull request, `<number>  merged|left open  <url>`, and under a merged one each of its commits, `<full SHA>  <subject>`, which is what a later record of the change cites. A kept branch that is checked out cannot be deleted; the tool says so, and you switch away and run `git branch -D` yourself.

## Running in the background

A replay and a landing can run for as long as CI takes, and a terminal that closes ends them. `--detach` starts the same command in the background, in a session of its own, and returns at once:

```bash
uv run python -m land_series --land --detach
```

The run writes what it shows as events to `runs/<id>/events.jsonl` under the clone's git directory (`land-series/`, beside the kept branches' records), with the process that runs it in `meta.json` and anything it printed outside the tool in `child.log`. The directory is the user's own (mode `0700`). Runs go side by side: [the next section](#several-series-at-once) says what keeps them apart.

| Command | What it does |
| :--- | :--- |
| `--attach [RUN]` | Draws the run from its start as it looked live, each check with the time it took then, follows it to its end and exits with its status. The run that is going when `RUN` is not given (the newest when none is, and a choice to make when several are), and a run's id may be cut short. Ctrl-C leaves the run going. A run that ended with status 0 is deleted once it has been drawn to its end, unless `--keep` is given |
| `--status [RUN]` | One line a run, newest first, with its series: `running`, `waiting` (on a question), `finished`, `aborted` or `died`, and the step each run that is going, and the newest, is at |
| `--abort [RUN]` | Names the run when several are going. Sends the run's session `SIGTERM`, as Ctrl-C would stop the same command, and says so in the log. A pull request it left open stays open, and `--land` continues from it |

A run that failed, died or was aborted is kept, with its log and `child.log`, so it can be read; a new run prunes the finished ones beyond the newest ten. A run nobody attached to stays until then. An attach whose run another terminal has just drawn to a clean end and deleted says so and ends with status 0.

An attach is a reader, so it can come and go, from another terminal or after the first has closed, and each draws the whole run again. A burst of live-block updates is recorded as its first, so the log stays small, and an attach that catches up draws only the last block.

The stop list and each merge are questions. A detached run has no terminal to ask, so it records the question and waits: the stop list's summary and diff, or the pull request and its review advice. An attach puts it to its terminal with the same prompts as a run in the foreground (`v` pages the diff) and writes the reply where the run reads it, so the run goes on from there. With no keyboard (a pipe) an attach shows the question and leaves it asked. `--yes` still skips the merge question, and `--accept-stops` still answers the stop list.

A reply is a file in the run's directory, so whoever can write it as this user can answer. That is what the same user can already do with `gh` and the clone. A web console that lands a series for a person who is not at the clone ([ADR 0114](../../decisions/0114-landing-a-series-from-a-device-other-than-the-laptop/revision-000.md)) needs the approval bound to the series and its trees instead, and is not this.

`--abort` and `--status` find the run's process by its command line, which names the run's directory, so a process that reused the id is not taken for it. A run whose process is gone without an end in its log is `died`, and its `child.log` holds what it printed on the way down.

## Several series at once

Each detached run replays on its own scratch worktree of the base, so series that do not depend on each other can be started one after another and replayed at the same time. A series is named by the slug of its first pull request, and a pull request's branch is its slug, so two series cannot hold one:

- A run says which slugs it holds when it starts, and a run started while another that is going holds one of them stops before anything runs, naming the slug and the run.
- A kept branch's record carries the series that left it. A replay of another series that would replace a branch that still exists stops, naming the slug and the series that holds it, until that series has landed, the pull request is given a slug of its own, or the replay [takes the branch over](#recutting-a-pull-request-under-another-series-name). A record whose branch has been deleted holds nothing: the next replay overwrites it, so `git branch -D` alone clears a block. A series redelivered with the same first slug replaces its own branches, whatever its files are called.

### Recutting a pull request under another series name

A series is named by the slug of its first pull request, so a recut that drops the merged first pull request and starts at the one that is still open has another name, and its first pull request's kept branch belongs to the old name. When the recut replaces that pull request (the open one failed a check and the fix is a new commit for it), name it:

```bash
uv run python -m land_series --land --take-over backup-archive-signing-stage-1
```

`--take-over SLUG` (repeatable) replaces the kept branch and record of that pull request although they name another series, and says so (`took over series/<slug> from series <name>`). Landing pushes the branch with a lease on the remote branch's current commit and reuses the open pull request from that branch, so it is the same pull request, updated. It is explicit because the tool cannot tell an abandoned series from one another file still holds. It is refused when:

- the slug is not one of this series' pull requests;
- the branch is checked out (switch away first);
- the branch tip is not the commit recorded, which is the same rule as for a branch of your own series: work done on it by hand is never overwritten.

Landing is one at a time per base. A `--land` takes a lock on the base (`land-series/locks/` beside the records) before it fetches or pushes anything, and a run that finds it held says `another run is landing on <base>; waiting for it to finish`, waits, and lands on what the other left; a base that moved meanwhile is [rebuilt](#when-the-base-moves) as usual. The lock belongs to the process, so a run that died releases it, and a replay without `--land` takes none.

### Following another series

A series written on top of another's unlanded pull request names it with `# after: <slug>` in its manifest, the slug being the branch of that pull request in the other series. Without the line the two are independent: each is replayed on the base, each lands on whatever the base is by then, and a base that moved is [rebuilt](#when-the-base-moves) or stops on a conflict. With it:

1. The replay starts from the kept `series/<slug>` instead of the base, so the series is checked on the state it will merge onto, and its record keeps the commits of that branch the base does not hold yet. If a run that is going holds the slug and has not kept the branch yet, the replay waits for it. With no kept branch and no such run it stops and says so. If the pull request landed from this clone, the replay says so and starts from the base, with nothing to wait for; if it landed from another clone, remove the line.
2. `--land` waits before it takes the landing lock, fetching the base every 30 seconds, until each of those commits is in it (matched by author time and subject, as every landed commit is, so a branch the other series rebuilt on the way in is still the one waited for), and gives up after six hours. It then lands as any series does: when the base holds exactly what the series was built on it goes on, and when it moved besides, it is rebuilt.

A `# after:` that names a pull request of the series itself, because the files of both series are given together, is met by the order they land in: the replay stacks them as it does any one series and neither waits nor looks for a kept branch. The pull request it names must come before every layer of its own file.

If the other series fails or is abandoned, nothing here lands the one that follows it: stop its run with `--abort`, or remove the line and replay it on the base.

A layer number such as `0001` belongs to its series file alone: it orders the commits within the file and groups them into one pull request, and a second series may use it again.

## What a failed check shows

When a required check fails, the run stops with the names of the checks that failed and, under each failed job, the part of its log that says why, so the maintainer need not open the web UI. It reads the log of each failed job of the pull request, not only the required ones: the check `matrix-jobs-gate` only reports that a matrix job failed, so the jobs that failed come first and the gate last. At most three jobs are read and the rest are counted.

[`ci_log.py`](../../../tools/land_series/ci_log.py) cuts a log to at most 40 lines of 200 characters, without the runner's checkout cleanup that ends every log. It recognises the output of pytest, Bats, pre-commit, BuildKit and Molecule, and keeps the lines that name the failure; any other log is cut to the output of the step that failed, from the last `##[endgroup]` before the first `##[error]`. A log it cannot read is said so, with the job's address: GitHub keeps logs for a limited time, a job still running has none, and a check that is not a job of Actions has no log to read. Each read is one `gh api` call and is retried as the other reads are; a failure to read a log does not change the failure that stopped the run. [`tests/land_series/ci_logs/`](../../../tools/tests/land_series/ci_logs) holds trimmed logs of failed runs that the tests cut.

## Advice on a review

After the replay, and again before each merge prompt of `--land`, the tool applies the criteria of [`pr-review.md`](../security/policy/pr-review.md#when-it-is-worth-asking) to each pull request's own commits and prints `Worth asking for a review:` with the criteria that tripped, the files that tripped them and a pointer to how to ask. A pull request that trips none gets no line. It is advice: it changes no exit status and stops nothing, a diff it cannot read gives none, and `--yes` skips the merge prompt and so its advice too.

## When a run stops

| Message or state | What to do |
| :--- | :--- |
| A kept branch changed, or is checked out | Switch to another branch and rerun the replay |
| The replay lists commits on the stop list | Type `v` to read the diff, then `yes`; without a terminal it stops ([the stop list](#the-stop-list)) |
| The review question refuses (anything but `yes`, or no terminal) | Nothing was pushed; run `--land` again to be asked again |
| `--land`: the base moved and the change conflicts with it, or `--no-rebuild`, or it moved again after two rebuilds | Run the replay again, resolving the conflict in the patches first |
| A pre-push hook fails | Fix the cause and run `--land` again, or replay if the series changed |
| `--land` says another run is landing on the base | Nothing: it waits for that run to finish and goes on; `--status` shows both |
| `--land` waits for the pull request it follows | Land that series, or stop this run (`--abort`); it goes on by itself once the commits are in the base |
| A branch is held by another series | The recut replaces that pull request: run again with `--take-over <slug>` ([when](#recutting-a-pull-request-under-another-series-name)). Otherwise give the pull request a slug of its own, or land that series first. A deleted branch holds nothing |
| A branch is held by a run still going | Wait for that run, or give the pull request a slug of its own |
| A detached run is `waiting` or `died` | `--attach` answers a question it waits on; for `died`, read the `child.log` it names, then run again |
| A required check failed, or 90 minutes passed | Read what the run printed under each failed check, or the pull request's checks; `--land` again continues |
| GitHub refuses the merge | Act on its reason; the pull request stays open and `--land` continues |

## Not for

- Changes to the rulesets or to who may bypass them.
