# Renovate

Self-hosted [Renovate](https://docs.renovatebot.com) opens the dependency update pull requests: image tags, GitHub Action pins, Python packages, pre-commit hooks and the pinned release downloads. It runs from [`renovate.yml`](../../../../.github/workflows/renovate.yml) and is configured by [`renovate.json5`](../../../../.github/renovate.json5). How the branches it targets are meant to change is [ADR 0076 (Branch separation)](../../../decisions/0076-keeping-what-production-runs-apart-from-work-in-progress/revision-000.md).

## How it runs

- The workflow runs daily at 17:37 UTC and on `workflow_dispatch`. Running daily rebases open branches and lets vulnerability alerts land the same day.
- `renovate.json5`'s `schedule` separately limits when it may open **new** branches and pull requests: Monday and Thursday, all day in `Asia/Singapore`. The run starts hours after its cron tick, so a window of a few hours would be missed. Branch updates and vulnerability-alert pull requests are not held to it.
- The job's own `GITHUB_TOKEN` is `contents: read`, enough to check the repository out. Renovate authenticates to GitHub as [its own GitHub App](#the-github-app), and the app's installation token is passed as a host rule for `api.github.com` so the custom datasources that read release metadata do not share GitHub's unauthenticated limit.
- Renovate's branches and pull requests are based on `maintenance`, not `main` (`baseBranchPatterns`). `rebaseWhen: behind-base-branch` rebases one only when `maintenance` has moved, which keeps a branch from being rewritten for no reason.
- The first step after checkout merges `main` into `maintenance` ([realignment](#realigning-maintenance)), so the run never starts from a branch that is behind production.
- `renovate-after-promotion.yml` dispatches the workflow on `main` when a pull request from `maintenance` merges, so the realignment and the rebases follow the promotion at once. It holds `actions: write` and nothing else, and acts only for a merged pull request whose head is this repository's `maintenance`.
- One run at a time: the `renovate` concurrency group queues a second run behind the first and never cancels it.

## Realigning maintenance

[`ci.branches.realign`](../../../../tools/ci/branches/realign.py) makes `maintenance` contain `main` before Renovate runs, and does only what the two branches need:

| State of the branches | What happens |
| :--- | :--- |
| `maintenance` already contains `main` | Nothing is pushed. |
| `maintenance` is an ancestor of `main` (after a promotion, say) | `maintenance` is fast-forwarded to `main`. |
| They have diverged | `main` is merged into `maintenance` with a merge commit. |
| The merge conflicts | The merge is aborted, `maintenance` is left as it was and the run fails. |

It never rewrites and never forces: every push is a plain push of a commit that has the old tip as an ancestor, so the remote refuses it if `maintenance` moved during the run. History is only added to because Renovate treats a pull request branch as edited when other authors' commits sit under it. `main` is only read.

A failed realignment fails the job before the Renovate step, which has no condition that would let it run anyway. To clear a conflict, merge `main` into `maintenance` by hand as [Dependency updates](../branching.md#dependency-updates) shows; the next run finds the branch current. The push uses the app's token, passed to git as a header for that one command, because the job's own `GITHUB_TOKEN` is refused on `maintenance`. `tools/tests/ci/branches/test_realign.py` runs each case on temporary repositories, and `test_renovate_workflow.py` asserts the step order and that nothing can skip the check.

## One manager per pin

Two managers that read the same line open two pull requests for one release. Each writes the value its own way, so merging one leaves the other in conflict.

- A pin a built-in manager already reads gets no `customManagers` entry. The `github-actions` manager reads the version input of the actions it knows, such as `tofu_version` of `opentofu/setup-opentofu`, and keeps the value's `v`.
- `renovate-version` is the exception: its regex manager stays, because the image inventory is built from `customManagers`, and a package rule turns the built-in reading off.
- To see which managers read a file, extract without opening anything, from the root of a checkout, and look for the file under `packageFiles` in the log:

  ```bash
  LOG_LEVEL=debug npx -y renovate --platform=local --dry-run=extract
  ```

## Image digests

Every docker image reference is pinned as `name:tag@sha256:digest` ([ADR 0108 (Images a deploy runs)](../../../decisions/0108-which-images-a-deploy-runs-and-where-they-come-from/revision-000.md)). The `docker:pinDigests` preset adds a digest where one is missing and moves it when a tag is rebuilt or a version changes.

- The docker-compose, dockerfile and ansible managers handle the digest themselves. Each custom regex manager for a docker image needs two things: a `currentDigest` group, `(?:@(?<currentDigest>sha256:[a-f0-9]{64}))?`, and an `autoReplaceStringTemplate` that ends in `{{#if newDigest}}@{{{newDigest}}}{{/if}}`. Without the group Renovate reads no digest; without the template it writes none, or drops the one a bump should keep.
- A manager's tag group must not match `@`: `[^"@]+`, not `[^"]+`, or the tag swallows the digest.
- Renovate compiles patterns with RE2 when it is installed, so a pattern has no lookahead, lookbehind or backreference. Extra named groups are not passed to the template, so it spells out whatever precedes the image (`openbao_image: "`), and a file holding several variables needs one manager per variable.
- Pin and digest-refresh pull requests are two groups, `docker image digest pins` and `docker image digest refreshes (same tag, rebuilt)`. Neither automerges through Renovate; the [automerge verdict](#automerge-verdict) reads the refreshes.
- `tools/tests/ci/images/test_remote.py` runs every docker manager over the real tree and fails one that lacks the group or the template, or whose template would change anything but the pin.

## Automerge verdict

Renovate's own `automerge` is off. Package rules only label: a digest refresh and a patch bump of a docker image get `automerge-candidate`, and a version update of OpenBao, rclone, step-ca, step-cli, LLDAP or the Beszel hub and agent gets `needs-manual-review`. [ADR 0108](../../../decisions/0108-which-images-a-deploy-runs-and-where-they-come-from/revision-001.md) sets which pull requests may merge without a person.

`.github/workflows/renovate-automerge.yml` runs on each Renovate pull request, checks out the base commit, and runs `python3 -m renovate_merge.decide` on the pull request's description, changed files and, for a digest refresh, its diff. The verdict is in the job summary, and the workflow acts on it with the run's own `GITHUB_TOKEN`, never the Renovate app's, since the app is a bypass actor of the ruleset:

| Verdict | What the workflow does |
| :--- | :--- |
| enable | `gh pr merge --auto --merge` for the head commit it read; GitHub merges when the required checks pass |
| hold | turns auto-merge off and adds `needs-manual-review` |
| not a candidate | nothing |

It enables only when:

- the author is the Renovate app, the base is `maintenance` and the label is Renovate's;
- the description is at level `none` in the [scan](../reviewing-renovate-updates.md), and on a refresh no changed line of the diff changes a tag;
- every update in the table is a digest change (a refresh) or a patch (any other pull request);
- no changed file is on `.github/automerge-unexercised-pins.txt`, the files that hold a pin and that no job runs the image from. A digest refresh may change such a file when every reference it gains there is also gained by a changed file that is not on the list, because a job then runs that digest.

Any other reason for holding is listed in the summary. A diff that cannot be read holds a refresh. A push to the branch starts the workflow again; auto-merge was enabled for the earlier commit, so GitHub does not merge the new one under that verdict.

`tools/tests/renovate_merge/test_unexercised_pins.py` derives that list from the tree and fails when a file holding a pin is on neither the list nor the watch set of a job that runs it, so add a new file to the list or give a job a watch on it.

## Pre-commit hook pins

A hook repository in [`.config/.pre-commit-config.yaml`](../../../../.config/.pre-commit-config.yaml) is pinned as `rev: <sha> # <tag>` ([ADR 0096 (Pre-commit hook pins)](../../../decisions/0096-knowing-the-pre-commit-hooks-that-run-are-the-reviewed-ones/revision-000.md)), and one regex manager on the `github-tags` datasource moves the tag and its commit SHA together. The datasource gives the commit SHA of a new tag, an annotated one included, as the peeled commit.

- **The built-in `pre-commit` manager reads `additional_dependencies` only.** It reads `rev: <sha>` as a version and proposes tags that are not newer than the pin, so a package rule turns off its `github-tags` handling. Its `pypi` handling of the exact-version `additional_dependencies` stays.
- **One file is read.** The root `.pre-commit-config.yaml` is a symlink to `.config/.pre-commit-config.yaml` that `git ls-files` lists as a second file, so a package rule disables the dependencies of the symlink and a bump is written to the real file once. Neither a manager's `managerFilePatterns`, which adds to its default, nor `ignorePaths`, which matches by substring and would drop the real file too, can do that.
- **The template writes the repository as `https://github.com/<depName>`.** A repository is therefore named in the config without a `.git` suffix, or a bump would rewrite the line it read.
- **`shellcheck-py` has its own versioning.** Its tags have four components (`v0.11.0.1-1`), which the default `semver-coerced` versioning treats as unstable and never offers, so a package rule sets `pep440` for it.
- **The three docker hooks' images are three more managers.** Each reads the `entry:` line after its hook's `id:` and writes the tag and digest back, so the two lines stay adjacent with nothing between them. A hook's command after the image (`hadolint`) is outside the match and stays. A bump of a hook repository does not move its image, nor the other way round.
- **One group.** Both managers' pull requests are in the `pre-commit hooks` group and are not automerged.

## Release age

A new docker image tag, or a new version of the Caddy DNS module (a `go` datasource), waits three days before Renovate opens its pull request (`minimumReleaseAge` in the rule for the `docker` and `go` datasources in [`renovate.json5`](../../../../.github/renovate.json5)), so a release its publisher or others pull back within that time never reaches review. A rebuilt tag waits again, since Docker Hub dates a digest by when its tag was last pushed.

- **Docker Hub only.** Renovate gets a docker image's release time from Docker Hub and from no other registry. A `ghcr.io` tag has none, so the rule sets `minimumReleaseAgeBehaviour: "timestamp-optional"` and those bumps are not delayed. Under the default, `timestamp-required`, they would be held as pending and never open.
- **Security fixes are not held.** `vulnerabilityAlerts` sets `minimumReleaseAge: null`, so a fix for a known CVE opens as soon as it is found.
- **The delay adds to the schedule.** Pull requests open only on Monday and Thursday, so a tag released just after a run can wait up to three days plus the days to the next one.

## The GitHub App

Renovate authenticates as its own **GitHub App**, installed on this repository alone ([ADR 0076 (Branch separation)](../../../decisions/0076-keeping-what-production-runs-apart-from-work-in-progress/revision-000.md)).

- Each run mints an installation token from the app's private key (`actions/create-github-app-token`); it lasts an hour and is revoked when the job ends.
- That token is the platform token, the `api.github.com` host rule and the credential for [realigning `maintenance`](#realigning-maintenance).
- Renovate commits through the API, so commits are authored by the app's bot, `wenenhoe-renovate[bot]`.
- Renovate treats a branch as edited when a commit has an author other than `gitAuthor`, and then stops updating it until the rebase/retry box is ticked. So `gitAuthor` is the bot's no-reply address, and the workflow sets the same as `RENOVATE_GIT_AUTHOR`; a test holds them equal. Changing the app means changing both.

| Setting | Holds |
| :--- | :--- |
| `RENOVATE_APP_CLIENT_ID` (Actions variable) | The app's Client ID, from its settings page. It is not a secret. |
| `RENOVATE_APP_PRIVATE_KEY` (secret of the `renovate` environment) | The whole `.pem` of a private key generated for the app. |

The key is a secret of the `renovate` environment, not a repository secret, and the job names the environment (`environment: renovate`). A repository secret is available to every workflow, so the key, which does not expire, would not be tied to a branch. An environment's secrets are released only to a job running from a branch its deployment branch policy allows, and this one allows `main` alone. The scheduled run starts from `main`, so it is unaffected; a manual run started from another branch is refused. The environment has no required reviewer, since one would hold every scheduled run.

The environment is a setting, and none of it is in the repository. To create it, or to check it:

```bash
gh api --method PUT repos/wenenhoe/homelab/environments/renovate -F 'deployment_branch_policy[protected_branches]=false' -F 'deployment_branch_policy[custom_branch_policies]=true' --jq '.name'
```

```bash
gh api --method POST repos/wenenhoe/homelab/environments/renovate/deployment-branch-policies -f name=main -f type=branch --jq '.name'
```

```bash
gh api repos/wenenhoe/homelab/environments/renovate --jq '{name, deployment_branch_policy}'
```

A repository secret of the same name must not exist: the job reads the environment's value first, but the repository one stays available to every other workflow.

The app's repository permissions, and what each is for. The workflow asks for exactly these, so a token holds nothing the app was not installed with:

| Permission | Access | Used for |
| :--- | :--- | :--- |
| Metadata | Read | Required by every app. |
| Contents | Read and write | Reading the repository and pushing Renovate's branches and the realigned `maintenance`. |
| Pull requests | Read and write | Opening, updating and labelling pull requests. |
| Workflows | Read and write | Updating the pinned action digests in `.github/workflows/`. GitHub refuses a push that changes a workflow file without it. |
| Issues | Read and write | The Dependency Dashboard issue. |
| Commit statuses | Read and write | The `renovate/*` statuses on its branches. |
| Dependabot alerts | Read | `vulnerabilityAlerts` in `renovate.json5`. Not "Dependabot version updates" or "security updates", which would compete with Renovate for the same changes. |

What the app may do on each branch is the rulesets' business, not the token's: it is on the bypass list of the ruleset for `maintenance` and `develop`, so it can push there without a pull request, and on no ruleset for `main`, where it can open a pull request and nothing more. `main`'s ruleset requires a pull request and the checks and refuses every update to anyone off its bypass list, with no bypass for the app, so the app cannot merge there whoever approves: an approval from the app counts as a review. Keep the repository setting that lets Actions approve pull requests off.

To rotate the key:

1. Generate a second private key in the app's settings and download the `.pem`.
2. Replace the secret of the environment, from the downloaded file:

   ```bash
   read -r -p 'path to the new .pem: ' pem && gh secret set RENOVATE_APP_PRIVATE_KEY --env renovate --repo wenenhoe/homelab < "$pem"
   ```

3. Run the workflow once and watch it:

   ```bash
   gh workflow run renovate.yml
   ```

4. Delete the old key in the app's settings, and the downloaded file.

To change a permission, change it in the app's settings and accept it on the installation, in the same change as the workflow's `permission-*` inputs and the table above; `tools/tests/ci/branches/test_renovate_workflow.py` fails when the workflow asks for something else.

## Validating the config

Renovate stops every pull request while `renovate.json5` is invalid, and only the scheduled run reads it, so a mistake that reached `main` was found by the bot's issue, not by a check. The `renovate-config-check` job runs [`ci.gates.renovate_config`](../../../../tools/ci/gates/renovate_config.py) when the config, `renovate.yml` or the check changes.

- It runs `renovate-config-validator --strict --no-global` from the Renovate image `renovate.yml` pins, `renovate-version` with its digest, in a container with no network. Judging the config by the version that will read it is the point: a Renovate release can start rejecting a value the previous one ignored, and the pull request that bumps the pin is the one that changes `renovate.yml`, so the bump is tried against the config before it merges.
- `--no-global` is required. The validator treats a named file as the self-hosted global config unless told otherwise, which checks the wrong option set for a repository's file. `--strict` also fails a config that needs migrating.
- The validator is the one every Renovate release ships (`renovate-config-validator`, [documented by Renovate](https://docs.renovatebot.com/config-validation/)), not a third-party action. The image also carries RE2, so the regex managers' patterns are checked by the engine that runs them.
- Exit status 1 is a rejection and prints the validator's output. Exit status 2 means no verdict: the pin cannot be read or Docker could not pull or run the image.
- A preset the config extends must be one Renovate ships; the container cannot fetch one from a repository.

`tools/tests/ci/gates/test_renovate_config.py` covers the command and each verdict, and `test_renovate_config_workflow.py` the job and its filter.

## Checking a run

- A run on any day but Monday or Thursday (`Asia/Singapore`) updates open branches and opens no new pull request.
- A `403` or `Resource not accessible by integration` in the log names the permission above that the app's token lacks. `Could not create token` or a `401` from the token step means the Client ID or key is wrong, or the app is not installed on this repository.
- The Dependency Dashboard issue lists every update Renovate knows of, including those held back by the schedule or by approval.
- To run it on another day, dispatch the workflow. Pull request creation still waits for Monday or Thursday unless the update is a vulnerability alert.

```bash
gh workflow run renovate.yml
```

Then follow it, picking the run when asked:

```bash
gh run watch
```
