# Writing a Series

What an author of a change does before the maintainer lands it: cut the commits into layers, name them, know which commits are on the stop list, and deliver with [`tools/deliver_series`](../../../tools/deliver_series), which builds the `.series` file, replays it and prints the handover. What the tool checks and skips is in [`delivering-a-series.md`](delivering-a-series.md). How the maintainer replays and lands the file is in [`landing-a-series.md`](landing-a-series.md), which an author need not read.

It runs only where `CLAUDE_CODE_REMOTE` is `true` and refuses anywhere else, since a series is written on a machine that is thrown away ([`hosted-sessions.md`](hosted-sessions.md)). A cut of the commits into layers comes first.

## Cutting a series

A layer costs and a commit does not. Each layer is a full CI run waited for before the next one opens, a merge to `main` ([a deploy](branching.md)), a confirmation by hand, and the unit one revert undoes. A commit costs none of that and keeps its own blame. A series is therefore a few layers of several commits each, never a layer per commit.

**A commit** is one logical change that stands alone. The replay checks every commit, so one that cannot pass without the next is not yet a commit. A change's tests and the docs that describe it ride with it, and a correction found while writing the series is made in the commit it corrects: a series adds no fix-up of its own, unlanded work.

**A layer** starts as the whole of one theme: everything in the series that serves one purpose, such as one feature, one fix, or one decision and the docs it moves. A second layer needs a reason from this list, and no other counts:

1. **A stage.** A project stage is one pull request ([What a stage is](../../projects/README.md#what-a-stage-is)).
2. **An order the checks force.** The replay judges a layer's project scope against the state before its pull request, so a widened `allowed_paths` has to merge in an earlier layer than the one that needs it. One early layer carries every widening the series needs, not one layer per widening.
3. **A revert of its own.** The rest of the series still makes sense without it, and the maintainer could want to undo one and keep the other. If both would always be undone together, they are one layer.
4. **A review.** A layer that trips a criterion of [`pr-review.md`](../security/policy/pr-review.md#when-it-is-worth-asking) stays apart from layers that do not, so the review attaches to the code that asked for it. The docs that describe that code stay with it.

These always join the layer that does the work, as commits in it:

- Opening a stage, marking it done, and any other edit to the project doc's table or status.
- Edits to one document, or to one project, decision or exploration: one layer, with a commit for each point that stands alone.
- A layer of fewer than about 30 changed lines that shares a file or a theme with a neighbouring layer.

A docs-only layer has a reason of its own only under the first two; otherwise it joins the nearest docs layer of the series, whatever the theme.

Before writing the manifest, list the layers and say under which of the four reasons each is separate from the one before. A layer with none becomes commits in that one. A layer past about six commits is checked the same way for a split.

## Naming a layer

A layer is known by two names: its slug, which is the branch and shows in the merge commit, and its title, which is a subject ([`conventions.md`](conventions.md#commits) has its form).

- **The slug names the theme.** Two to four words, about 30 characters at most. It leaves out what the title carries, the type (`feat-`, `docs-`) and the kind of file (`-exploration`), and it names the theme rather than the step (`gateway-vm-startup-order`, not `stage-four-done`). Layers of one series that carry on one piece of work begin with the same word, so their branches sort together.
- **The title names the layer.** It is the one line `main`'s history keeps for the change, so it says what the whole layer is for. A layer of one commit is titled by that commit's subject. A layer of several is given a title in [the plan](#the-plan), because its first commit is in dependency order and usually names one step, such as a refactor; it is left out only when the first commit already names the layer.

## The stop list

A commit that changes `.githooks/`, `.pre-commit-config.yaml`, `.config/`, a workflow, an action, `.claude/`, `tools/` or the Python dependencies (`pyproject.toml`, `uv.lock`) is on the stop list, since that code can run on this machine: the replay and the checks run most of it, and Claude Code runs the hooks `.claude/` names when a session is opened in the clone. The paths come from the commit `git am` makes, with every hook off, not from the patch text, so no way of writing a patch hides one, and every commit is applied before anything is asked, since applying runs nothing it adds.

Only `.github/workflows/` and `.github/actions/` of `.github/` are on the list, so a commit that changes `.github/molecule-shards.yml` is not. [`deliver_series`](delivering-a-series.md#the-handover) still names a layer that changes anything under `.github/` among those that touch a hook, CI or tooling path.

A series with a commit on the stop list is refused by `deliver_series` until its patch was read: read each one, then pass `--patches-read`. The handover names those commits with their files so the maintainer reads them too.

## The plan

One line per layer, in landing order, in a file written outside the checkout:

```text
<slug> <number of commits> [<title>]
```

- The commits are those above `origin/<base>`, oldest first, and the counts add up to all of them.
- A layer of one commit may leave out its title, which is then its commit's subject. A layer of several is given one, a subject of [the commit form](conventions.md#commits) of at most 72 characters ([naming a layer](#naming-a-layer)).
- Numbering starts at `0001`, or after the highest number in each series file given with `--after`, the files not yet merged. A slug of those files is not reused.

For example, a layer of two commits and one of a single commit:

```text
gateway-vm 2 feat(gateway): declare the production gateway
gateway-docs 1
```

## Running it

From `tools/` in the checkout, with the branch on the tip of the base:

```bash
# paste alone; it waits for the plan file's path
read -r -p 'plan file: ' plan
```

A replay can run longer than the 10 minutes a foreground command is given, so run it in the background, with what it prints in a log file. Pass `--patches-read` only after reading the patches of the commits on the stop list:

```bash
out=$(mktemp -d)
log="$out.log"
(uv run python -m deliver_series "$plan" --repo .. --out "$out" --patches-read; echo "exit $?") > "$log" 2>&1 &
run=$!
```

Then wait for the process rather than for a length of time. This returns when the run ends, or after 590 seconds, in which case run it again:

```bash
timeout 590 tail --pid="$run" -f "$log"
```

The options:

| Option | Meaning |
| :--- | :--- |
| `--patches-read` | The patches of the commits on [the stop list](#the-stop-list) were read, so they may be replayed. Without it a series with such a commit is refused, naming the commits and their files |
| `--build-only` | Write the series file and stop: nothing is replayed, no hook is skipped and no handover is printed |
| `--out DIR` | The directory for the series file and its log, a new one otherwise. One inside the checkout is refused, since the file would be an untracked change |
| `--base BRANCH` | The branch the series lands on, `main` otherwise; it puts `# base: BRANCH` in the manifest |
| `--after FILE` | A series file not merged yet, which numbering follows (repeatable) |
