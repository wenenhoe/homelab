# Reviewing and Merging Renovate's Updates

How the open Renovate pull requests into `maintenance` ([`branching.md`](branching.md#dependency-updates)) are read for breaking changes and merged, and how the batch is then put up for promotion, with [`tools/renovate_merge`](../../../tools/renovate_merge). It is run by the maintainer, or by a session the maintainer starts that is shown its summary; it merges under the maintainer's own `gh` login, and a session never holds one.

Run it from anywhere inside a clone of the repository, from `tools/` for the module path:

```bash
cd tools
uv run python -m renovate_merge summary                    # read the pull requests, write the summary, print one line each
uv run python -m renovate_merge show 123                   # read one pull request's notes, matched lines marked
uv run python -m renovate_merge ack 123                    # mark a flagged one whose notes you have read
uv run python -m renovate_merge merge                      # merge those at level none, and those acknowledged
uv run python -m renovate_merge merge 123 125              # merge these, whatever their level
uv run python -m renovate_merge promote                    # open the pull request into main, and stop
```

The checkout is the git root of the current directory (`--repo` names another). `merge` takes the summary that `summary` wrote by default; a first argument that is not a number is the path of another `summary.json`. A number is a pull request. [A clone sets once](#settings-a-clone-keeps) what would otherwise be repeated on each command.

## Settings a clone keeps

A clone keeps two settings in its own git config, so a repository that is not this one needs no flag for them:

```bash
git config --local renovate-merge.base main
git config --local renovate-merge.allow-main true
```

`base` is the branch `summary` reads when `--base` is not given, `maintenance` otherwise. `allow-main` is the [`--allow-main`](#a-repository-whose-main-deploys-nothing) of both `summary` and `merge`. A flag overrides the config. Only the clone's `--local` config is read, never a file in the working tree or the summary: a pull request can change those, and what permits a merge into `main` must not be changeable by what is being merged. A value git cannot read as a boolean leaves `allow-main` off. With `allow-main` set, a merge into `main` is still confirmed by typing `main`, and `--yes` is still refused for it.

## The summary

`summary` lists the open pull requests into `maintenance` (`--base` names another branch; `main` is refused unless [`--allow-main`](#a-repository-whose-main-deploys-nothing) is given or set) whose head branch starts with `renovate/`, is in this repository, and whose author's login names Renovate. For each it reads the description Renovate wrote:

- The **table of updates**: each package with the version it moves from and to. A digest, even one that starts with a digit, is not a version, and a pin or lockfile row with no old version is not listed. A version after a range operator (`==6.0.3`, `^1.2.3`) is read as that version. A change of the first number is `major`; a change of the second number of a `0.x` version is `pre-1.0 minor`, since semver lets that break.
- The **release notes** section, with Renovate's HTML wrapping removed. A pin, a digest refresh or a lockfile update has none.
- The **lines that look like a breaking change**, found by a word search over the release notes:

| Category | Matches | Strength |
| :--- | :--- | :--- |
| breaking | `BREAKING`, an incompatibility, a `feat!:` commit | stronger |
| warning | a `⚠` anywhere in the description (Renovate's own marker), a GitHub `[!CAUTION]` alert in the notes, a `[!WARNING]` or `[!CAUTION]` block of Renovate's own | stronger |
| alert | a GitHub `[!WARNING]` alert in the notes: what an author wants a user to read, such as a CVE in a part the default setup does not use | weaker, and read under any heading |
| security | a CVE or advisory identifier | shown, not counted in the level |
| removal, deprecation, migration, changed default | the words for each | weaker |

The weaker words are not matched in an entry that opens like routine commit work (`fix:`, `refactor:`, `chore:`, or a changelog's `bugfix:`, `enhancement:` and `api-change:`) or under a heading of routine work (fixes, features, documentation, chores, build, tests, dependencies, `What's Changed`), since those describe the project's own tidying; `Changes` is read. `no longer` counts only before something a user relies on (`no longer required`, `supported`, `shipped`, `do this by default`), not before a failure (`no longer panics`, `no longer leaked`), `drop` only as `drop support`, and removing something `unused`, `obsolete`, `stale`, `redundant`, `temporary` or `stray` is tidying. A rename is not matched: in a changelog it is most often a file. A line the notes repeat is reported once. A CVE fixed in a release is a reason to merge it, so a `security` line is printed and does not move the level; a major version that fixes one is still `breaking`. A warning block of Renovate's own holds the pull request, with what it says on the flagged line, except `Some dependencies could not be looked up. Check the Dependency Dashboard`, which says some images were skipped this run and nothing about the ones in the pull request: it is printed as a `notice`. The exception names that sentence, so a Renovate warning not seen before still holds. A `Removed` or `Deprecated` heading counts only when something other than `Nothing` or `None` is listed under it.

Each pull request gets a level:

| Level | When |
| :--- | :--- |
| `breaking` | A major version, a stated breaking change or a warning. |
| `notable` | Any weaker match, an alert, or a `0.x` minor bump. |
| `none` | Nothing matched, or only a security line or a Renovate notice. This is the absence of a match, not evidence that nothing changes. |

`summary` prints one line per pull request to stdout, most severe first: its number, level, the packages with their old and new versions (the first three, then a count), a tag when it applies (`auto-merge`: GitHub's auto-merge is enabled on it; `held`: it is labelled `needs-manual-review`; `acknowledged`) and the categories matched, with the path of the full notes below. `--full` prints the whole Markdown report instead. Either way the Markdown and a JSON copy are written to `summary.md` and `summary.json` in `renovate-merge/` inside the git directory (`--out` changes it), so neither shows up as an untracked file; the JSON holds each pull request's release notes, which `show` reads. The Markdown is most severe first too. The release notes are upstream text that anyone who publishes a release can write. The Markdown says so at the top and quotes every note and every matched line in a code fence longer than any run of backticks inside it, so what is quoted cannot end the quote. A reader, a person or a session, takes it as data. A session that is to read the notes itself uses `--full` or `show`.

### Reading one pull request

```bash
uv run python -m renovate_merge show 123                   # its updates, then its notes by package
uv run python -m renovate_merge show 123 --flagged         # only the matched lines, with a line of context
uv run python -m renovate_merge show 123 --package tool    # one package of a grouped pull request
uv run python -m renovate_merge show 123 124 --full        # several, each package's notes uncut
```

`show` reads the default `summary.json`, or the one named before the numbers, and prints each pull request with the lines the word search matched marked `>` and followed by their categories, where they stand in the notes. Each package's notes are cut as `--notes-characters` cut them in the summary unless `--full` is given. On a terminal, output longer than the screen goes through `$PAGER` (`less -FRX` when it is unset); `--no-pager` prints plainly with no colour. Everything printed from a pull request has its terminal control sequences removed first, since the notes are written by whoever publishes a release; only the colour the tool adds reaches the terminal. A summary written before `summary.json` held the notes says to run `summary` again. `--notes-characters` limits how much of each package's notes is printed, so that a long first package of a grouped pull request does not hide the others; the level is worked out from all of the notes. The notes are only what Renovate copied into the description, which for a project that tags several releases between two versions can be one release's entry and not all of them: for a `0.x` bump, read the project's own changelog.

## Acknowledging notes

`ack 123` records that you have read a flagged pull request, so a `merge` with no numbers takes it with the clean ones. The record is kept in `acknowledged.json` beside the summary, in the git directory, and holds a fingerprint of the pull request's updates, release notes and matched lines as the summary showed them. It covers only that content: when Renovate moves the pull request to a newer release, or its notes gain a flag, the next `summary` says the acknowledgement no longer applies and drops it, and the pull request is read again. `ack --list` shows each record and whether it still holds, `ack 123 --clear` removes one, and a pull request that is closed or merged is dropped at the next `summary`, or by `merge` when it merges one. `merge` deletes the file with the summary once none of the summary's pull requests is open. A clean pull request has nothing to acknowledge. The file is local to the clone, and a merge into `main` still needs `--allow-main` and the branch typed.

## The merge

`merge` reads a `summary.json` and merges the pull requests named after it, in number order with the digest-refresh group last, or with none named every one at level `none` and every one [acknowledged](#acknowledging-notes), except those GitHub's auto-merge is enabled on, which it merges itself (`merge` names them on stderr as left to auto-merge). A pull request at any other level is merged only when its number is given or it is acknowledged: either is the statement that its notes were read.

The digest-refresh group goes last because it edits the same line of an image as a version bump of that image. Merged after the bump, Renovate rebuilds the refresh on the bumped line and drops that image; merged before, the bump conflicts and is rebased by hand. A refresh is read from its diff as well as its description: a changed line that is not the same line with another `sha256:` digest, such as a tag put back by a hand-resolved rebase, marks it level `breaking` as `tag-change`, and so does a diff GitHub would not serve. Rebase a conflicted Renovate pull request with its rebase checkbox, which recomputes it from the new base, and never by hand.

It first checks that `gh` is logged in and reads, once, the checks the rulesets require on the branch (or [the manifest](#checks-the-rulesets-do-not-serve), per pull request), and asks once for the whole list (`--yes` skips the question; with no terminal and no `--yes` it merges nothing). Then for each pull request it:

1. Reads its state from GitHub and leaves it alone unless it is still open on the summary's branch and its **head is the commit the summary read**. Renovate force-pushes a branch when it updates it, so a head that has moved carries notes nobody read; run `summary` again.
2. Waits until every required check has passed, polling every 20 seconds for up to about 90 minutes. A required check not reported yet is waited for, a skipped one counts as passed, and one that failed or was cancelled leaves the pull request open.
3. Runs `gh pr merge --merge --delete-branch --match-head-commit <that commit>`. GitHub refuses a merge whose head is not the commit named, so a push between the last read and the merge cannot slip in.

Progress goes to stderr under a heading per pull request, and while the checks are awaited, on a terminal, a block shows how many required checks have passed and which have not, erased when the wait ends. The run ends with `merged N of M` and its time; each result line on stdout is `#N  merged|not merged: <reason>  <url>`, with a `✓` or `✗` before it on a terminal. A pull request that is left, for any reason, is reported with the reason and the run goes on to the next; the run exits non-zero when any was left. It never passes `--admin`: `maintenance` requires a pull request and the checks and no review, so a pull request whose checks passed merges without the bypass, and one GitHub refuses stays open with GitHub's own reason. It does not merge into `main`, whatever the summary says, unless `--allow-main` is given or set for `merge` as well: a merge there can be a deploy.

`--dry-run` reads each pull request as it stands, prints whether it would merge, still has checks to pass or failed, and merges and asks nothing.

When the run is over, `merge` deletes the summary it was given, and the `summary.md` beside it when the file is named `summary.json`, once none of the summary's pull requests is open: each is merged or closed. It reads the open pull requests into the summary's branch once to know. A summary with a pull request still open is kept, so one merged by number leaves the rest to be merged from the same summary, and so is one whose open pull requests cannot be read. A dry run and a run that was not confirmed delete nothing, and `--keep-summary` leaves the files whatever the state. The next `summary` writes them again.

## A repository whose `main` deploys nothing

In this repository a merge to `main` is a deploy, which is why `main` is refused as a base. The tool also serves a repository where Renovate's pull requests target `main` and nothing deploys from it. There the clone is [set once](#settings-a-clone-keeps), and then no flag is needed:

```bash
uv run python -m renovate_merge summary
uv run python -m renovate_merge merge
```

Without the config, `--base main --allow-main` is given to `summary` and `--allow-main` to `merge`.

The permission is not read from `summary.json`: a summary that names `main` is refused by `merge` without it, so a file cannot grant it to itself. With the permission `merge` asks for the branch name to be typed (`Type 'main' to merge them:`, not `yes`), and `--yes` is refused with it, so a merge into `main` is never unattended. Everything else is as above, including the wait for the required checks and the absence of `--admin`. `promote` only knows `maintenance` and `main` and is not used there.

### Checks the rulesets do not serve

`merge` reads the required checks from the branch rulesets. GitHub does not serve them for a private repository on a free plan (the call fails with HTTP 403), and classic branch protection is limited the same way, so there is nothing to read and GitHub requires nothing. Two things name the checks to wait for instead. The first that applies is used:

1. `--require-check NAME`, repeated for each check, names them on the command line and skips everything else.
2. A manifest, `.github/required-checks.yml` on the base branch, which `merge` finds without a flag.

The manifest lists each check by the name `gh pr checks <number>` prints. A check with no `paths` is needed on every pull request. A check with `paths` is needed only when the pull request changes a file matching one of them, which is how a workflow with an `on.pull_request.paths` filter behaves: on any other pull request it posts no check at all, and a fixed list would wait for it until the time limit.

```yaml
checks:
  - name: validate
  - name: mermaid-check
    paths: ["**/*.md", "tools/doc_checks/**", ".github/workflows/mermaid-check.yml"]
```

- **Where it is read from.** `origin/<base>`, fetched first, never the working tree or the pull request, so a pull request cannot change what it is held to. When the fetch fails the copy already held is read, and a line says so. A base with no manifest uses the rulesets, and a base with neither merges nothing and says how to name the checks.
- **How paths match.** As `PurePosixPath.full_match` does, which agrees with GitHub's filter for `*` (not across a directory), `**`, `?` and `[]`. A pattern starting with `!` is refused, since GitHub reads it differently. The files are the pull request's changed files, a renamed one under both names.
- **What is refused.** A manifest that is not YAML, has a key other than `checks`, lists no check, names one twice, or gives a check an unusable `paths` stops the run before anything is merged.
- **What it does not do.** It does not read the workflows. Whoever owns the repository keeps the manifest true, ideally with a generated file and a check for drift.

The wait is the same either way: a check not reported yet is waited for, a skipped one counts as passed, and one that failed or was cancelled leaves the pull request open. A name no check ever reports is waited for until the time limit, so run `--dry-run` first: it says `checks still to pass` for a name that does not match. GitHub enforces nothing in such a repository, so the named checks are the only gate besides the head commit the summary read.

## Promoting

`promote` opens the pull request that promotes `maintenance` into `main` ([`branching.md`](branching.md#promoting)) and stops. It never merges it: a merge to `main` is a deploy, so that stays the maintainer's, made by hand with a merge commit and the bypass.

It fetches `main` and `maintenance` and takes the batch from git: the pull requests merged into `maintenance` along its own line since `main` last held it, which leaves out a merge of `main` into `maintenance` and anything `main` already has. Commits made straight on `maintenance` are listed apart. It reads those pull requests from GitHub and gives each Renovate one the same level `summary` gives, so the description is a table of number, title, level and the categories matched. It carries no release-note text, and each title is an inline code span so a package name such as `@types/node` notifies nobody. A pull request GitHub no longer lists is shown by its branch name with no level.

The description has no [promotion checklist](ci/pipeline.md#promotion-checklist) markers, so the workflow that writes that block appends it. When a pull request from `maintenance` into `main` is already open it is reported and left as it is, since the workflow keeps its block in the description. It asks once before opening (`--yes` skips the question; with no terminal and no `--yes` it opens nothing), `--dry-run` prints the title and description and opens nothing, and it stops when `maintenance` holds nothing `main` lacks.

## After a merge

Renovate rebases its other open branches onto `maintenance` at its next run (`rebaseWhen: behind-base-branch`, [`renovate.md`](ci/renovate.md#how-it-runs)); the tool does not update a branch itself, because a commit by anyone but the bot makes Renovate treat the branch as edited. Merging several pull requests in one run therefore merges each at the checks it already had. The checks run again on the pull request that promotes `maintenance` to `main` ([`branching.md`](branching.md#promoting)), over all of them together.

The tool starts `gh` and `git` through `land_series.run`, and reads the required checks with `land_series.land.required_checks`, so a missing program, a hung one and a failed one are told apart as they are in [`landing-a-series.md`](landing-a-series.md#failures-and-the-network). Reads are tried up to three times when the failure looks like a dropped connection; a merge is never repeated.
