# Doc Checks

The hooks and jobs that keep the docs consistent with the files and config they describe. The checks on project and decision records are in [Project and Record Checks](project-checks.md); how all of them sit in the pipeline is in [CI: PR Checks](../engineering/ci/pipeline.md).

| Check | Module in [`tools/doc_scripts/`](../../../tools/doc_scripts) | Runs in | Needs history |
| :--- | :--- | :--- | :--- |
| [Index generation](#doc-index-generation) | `generate_doc_indexes` | pre-commit, post-checkout, post-merge, post-rewrite; CI | no |
| [Drift](#docs-drift-check) | `check_doc_drift` | pre-commit; CI | no |
| [Moved files](#moved-file-check) | `check_moved_files` | pre-commit; CI | yes |
| [Retired numbers](#retired-number-check) | `check_retired_numbers` | pre-commit; CI | no |
| [Command blocks](#command-block-check) | `check_command_blocks` | pre-commit; CI | no |
| [Mermaid render](#mermaid-render-check) | `check_mermaid` | the `mermaid-check` CI job | no |

In CI, the pre-commit checks run in [`pre-commit-checks`](../engineering/ci/pipeline.md#jobs). To run the four checks on the whole tree, from the repository root:

```bash
for hook in check-doc-drift check-moved-files check-retired-numbers check-command-blocks; do
  pre-commit run -c .config/.pre-commit-config.yaml "$hook" --all-files
done
```

## Where a check runs

A check runs where its fault can appear. A fault enters by an edit to the doc a rule judges, by an edit to another file the rule reads (a link, a renamed file, a decision revision's state), or by a transition (a project starts building, a record is accepted, a doc is deleted).

| The rule | Run it | Why | Here |
| :--- | :--- | :--- | :--- |
| Holds of the tree whatever changed it | On the whole tree, every run | Any edit can break it, and the tree is read in seconds | The [drift check](#docs-drift-check) and the `always_run` hooks above, which take between about 0.3 and 5 seconds each |
| Holds of the tree, but only files of one kind can break it | On the whole tree, filtered to those files | A cheaper run that cannot miss a fault | The hooks with a `files:` filter, and the `detect-changes` filters of `pr-checks.yml` |
| Compares a change with its base, or judges a transition | On the change | The base is part of the rule, or the fault exists only at the transition and later edits may depart from it | The [project and record checks](project-checks.md): scope against the base's scope, a plan confirmed before building, a closing project leaving no unaccepted revision, a frozen section of an accepted record |

A rule that holds of the tree is not moved to the change to save time: it then misses the edit that breaks it later, which is how a project doc came to declare neither of `super_project:` and `standalone:` unseen. A rule that needs the base is not moved to the tree. A new check is placed by this table.

## Doc index generation

[`generate_doc_indexes.py`](../../../tools/doc_scripts/generate_doc_indexes.py) reads every project and decision revision's frontmatter, validating it, and writes three views whole. The hook runs before markdownlint and the drift check, so a bad generation is caught by what follows.

| View | Sections |
| :--- | :--- |
| `docs/project-planning.md` | Roadmap, Super Projects, Projects, Decisions awaiting a project, Open explorations |
| `docs/decision-index.md` | By number, By topic, Open decisions, History |
| the coverage table ([`doc_coverage.py`](../../../tools/doc_scripts/doc_coverage.py)) | `## Apps`: each app's hosts, volumes, routes, backup, service record and recovery tier, from the app catalog and inventory. It reads no exercise result |

Each view's title and introduction come from [`view_intros/`](../../../tools/doc_scripts/view_intros). The views are git-ignored; the hook also runs after a checkout, merge or rebase so a clone has them. To write them by hand:

```bash
cd tools && uv run python -m doc_scripts.generate_doc_indexes
```

Nothing is stored for what the views compute:

- **Project tables:** the Unblocks counts, Status and Blocker cells, row order, and the approved-first order of decisions come from frontmatter alone.
- **Reliance:** the index's "Relies on" note, and a project's "rests on ADR-NNNN (state)" label while its revision has an unmet `relies_on:` ([ADR 0082 (Choosing the next project)](../../decisions/0082-choosing-the-next-project.md)).
- **Cites and cited by:** the index's "Cites" and "Cited by" notes and the same two rows in a decision page's header. A record cites the records that the links in the text of its file name, a link to its pending copy counting for the record, and is cited by those whose file links it. Frontmatter and a link to itself are not read, so a lineage that cites nothing and is cited by nothing has neither ([ADR 0037 revision 8 (Decision and project workflow)](../../decisions/0037-decision-and-project-workflow.md)). The links are read as [the drift check](#docs-drift-check) reads them.
- **Roadmap:** a row per initiative in the numbered list under [`## Initiatives`](../../projects/README.md#initiatives), then one for the projects that declare `standalone:` when there are any, and one for projects with neither when there are any. A project is In progress (building or de-risking), Startable (not started, Blocker `—`) or Waiting; a done one is not shown. That list is the only stored order.

The generator writes nothing, naming each problem, when a `super_project` is missing from the list, an initiative is listed twice or unused, or two records share a number (see the [renumber helper](project-checks.md#renumbering-a-patch-series-lineages)). A stale view fails the commit and shows the diff.

## Docs drift check

[`check_doc_drift.py`](../../../tools/doc_scripts/check_doc_drift.py) checks presence and shape, not content: it cannot tell that a description is wrong, only that something is missing or a documented thing is gone.

### Indexes and reference tables

| Check | Fails when |
| :--- | :--- |
| Indexes | A doc under `docs/`, `docs/decisions/`, `docs/architecture/`, `docs/projects/` (one level) or `docs/topics/` (any depth, by relative path) is not linked in that directory's `README.md`, or the README links a missing file |
| Ansible tables | The Playbooks and Roles tables of [`ansible.md`](../deploy/ansible.md) do not list exactly the playbooks and role directories |
| Molecule matrix | The Scenario matrix of [`molecule-testing.md`](../testing/molecule-testing.md) does not list exactly the scenario directories |
| Idempotence exceptions | The Idempotence exceptions table of [`molecule-testing.md`](../testing/molecule-testing.md#idempotence-exceptions) does not list exactly the scenarios whose `scenario.test_sequence` leaves out `idempotence`. A scenario with no `test_sequence` keeps the step, so it is not an exception |
| Deploy plays | The Plays table of [`deployment-flow.md`](../deploy/deployment-flow.md) lacks a row per play of `deploy.yaml`, numbered from 0. Wording is not compared |
| CI jobs | The [Jobs table](../engineering/ci/pipeline.md#jobs) misses a `pr-checks.yml` job other than `detect-changes` and `trivy-scan` |
| Scheduled jobs | The Schedule overview table of [`scheduled-jobs.md`](../engineering/ci/scheduled-jobs.md#schedule-overview) lacks a row for a workflow with a `schedule` trigger, has a row for one without, or gives a cron that differs from the workflow's |
| Service records | An `app_catalog` entry's `doc:` is missing, or the doc lacks a non-empty `Dependencies`, `Data`, `Exposure`, `Threat model`, `Observability`, `Disaster recovery` or `Lifecycle` section, in that order ([below](#service-records)) |
| Fetch hosts | An entry of [`.claude/fetch-hosts.json`](../../../.claude/fetch-hosts.json) has a host the guard would not match (not lowercase, a wildcard, a path), repeats a host, has a `path_prefix` that does not start and end with `/`, or has a `for` that is not `app:<name>` (a key of `app_catalog`), `role:<name>` (a directory of `ansible/roles/`), `path:<path>` naming something that exists, `decision:ADR-<number>` naming a decision that is `working` or `approved`, or `exploration:<slug>` naming an exploration that exists, so an entry for a candidate tool fails when its record ends. An acknowledged app is gone, has a host too, or has no reason. A host differs from the table under [Fetching a page](../engineering/hosted-sessions.md#fetching-a-page). An app with no host and no acknowledgement is a warning, not a failure, because a new host widens what the subagent can read and naming one is the maintainer's decision, which a failing run would turn into an entry written to satisfy the check ([ADR 0122 revision 2](../../decisions/0122-where-coding-agent-work-runs.md), [`doc_fetch_hosts.py`](../../../tools/doc_scripts/doc_fetch_hosts.py)) |
| NIST alignment | An ADR linked from [`nist-800-53-alignment.md`](../security/policy/nist-800-53-alignment.md) has no row under its `Reviewed at`, or its revision has risen past the row |
| Policy flow names | A row of the [zone policy](../infra/tofu/opnsense-gateway.md#zone-policy) lacks a unique flow name, a link to that section names no flow, or a doc linking the gateway doc cites a row by number ([`doc_policy_flows.py`](../../../tools/doc_scripts/doc_policy_flows.py)) |

### Links and mentions

| Check | Fails when |
| :--- | :--- |
| Anchors | A `#anchor` reference anywhere, YAML and Python comments included, has no heading that slugs to it |
| Relative files | A `./` or `../` link from markdown to a config, script or data file does not resolve |
| Record paths | A `docs/decisions/` or `docs/projects/` `.md` path written anywhere, comments included, does not exist. A path containing `NNN` is a placeholder; name a deleted file without its path |
| View and site links | A generated view is linked by file path (views may link each other), or a link to the site names no page, heading or section ([linking a view](doc-site.md#linking-a-view)) |
| Lineage names | A link reading `[ADR 0044 (CD agent trigger)]` does not carry the lineage's `short:` name. A number alone is not checked ([citing](../../decisions/README.md#citing-a-decision)) |
| Stage words | Outside projects, decisions and explorations, one paragraph, item or row both uses a stage, phase or track word and links a project or names a `PROJ-` id ([`doc_stage_words.py`](../../../tools/doc_scripts/doc_stage_words.py)). The vocabulary is deleted with the project |
| Explorations | The frontmatter lacks `type: exploration`, `status: open`, `topic` or an `id` of `EXP-` plus the file name, `related` names no real lineage, or a file outside the directory (but the planning view) names an [exploration](../../explorations/README.md) |

### Decision records

| Check | Fails when |
| :--- | :--- |
| Lineages | A lineage breaks [its rules](../../decisions/README.md#records) or [states](../../decisions/README.md#states): a pending copy that is not one revision on from its file, two `approved`, `title`, `short` or `topic` differing between the file and its copy, a repeated `short`, a `supersedes`, `superseded_by`, `narrows` or `related` field, none of which exists, a bad `former_ids`, a log that breaks [its rules](../../decisions/README.md#records), or a record absent from the index |
| Headings | A record does not open `# NNNN. <title>`, or has a `**Status:**` line |
| Assumptions | An `approved` or `accepted` revision has a bullet under `Assumptions` ([the gate](../../decisions/README.md#assumptions)) |
| Weight | `weight` is not `full` or `light`, or a `light` revision has a forbidden section or exceeds `LIGHT_MAX_WORDS` ([weights](../../decisions/README.md#weights)) |
| Revision log | A [single-file record](../../decisions/README.md#records) lacks `## Revision log` as its last section, has rows that do not run from its `revision:` down to 0 or lack the columns, a date or a reason where one is required, or has a pending copy whose rows below its own differ from the file's ([`doc_log.py`](../../../tools/doc_scripts/doc_log.py)) |
| Pending copy | A `.next.md` has no file beside it, is not one revision on from it, or a `light` record is `approved` |

### Projects

| Check | Fails when |
| :--- | :--- |
| Status | A project's `decision:` revision is not in the state its status needs, or its status disagrees with its stage table ([lifecycle](../../projects/README.md#lifecycle)). A project without `decision:` is not gated |
| Dependencies | `depends_on` names a missing project or itself, or forms a cycle |
| Non-build stages | A stage matching `STAGE_KINDS` in `doc_scope.py` is not `Done` ([what a stage is](../../projects/README.md#what-a-stage-is)) |
| Plan | A project whose decision is `working` lacks `plan: draft` |
| Grouping | A project doc declares neither or both of `super_project:` and `standalone:`, or is `standalone:` beside a coupling signal: a `depends_on` entry between it and another project, in either direction, or the same `decision:` or `also_implements:` lineage, whichever revision. A topic in common is not a signal. The failure names the project, the other project and the signal, and gives the two ways out: join the initiative of the project it is coupled with, or, when that project has none, give both a `super_project:` in the same change and add the initiative to the [Initiatives](../../projects/README.md#initiatives) list ([`doc_grouping.py`](../../../tools/doc_scripts/doc_grouping.py), [ADR 0037 (Decision and project workflow)](../../decisions/0037-decision-and-project-workflow.md)) |

### Reliance and warnings

A declared `relies_on:` on an `approved` or `accepted` revision is met when every target lineage has an `accepted` revision ([relying on a lineage](../../decisions/README.md#relying-on-another-lineage), [`doc_reliance.py`](../../../tools/doc_scripts/doc_reliance.py)). A `working` revision is never checked, and `related:` and prose links are never read as reliance. Two things read it, for different entries:

- **A reliance a change adds fails.** The [new reliance check](project-checks.md#new-reliance-check) compares with the base branch and fails an entry that was not already in an `approved` or `accepted` revision there, whose target has no `accepted` revision. It is one of the checks `check_doc_change` runs, in the commit hook and the pull request job.
- **A reliance that already stands is a warning.** `check_doc_drift.py` prints an unmet one as a `::warning::` and does not change the exit status. `--strict` makes each one an error; no hook or workflow passes it yet. The change that clears the last standing entry switches CI to `--strict`, and the paragraph on the warning goes with it ([ADR 0080 revision 1](../../decisions/0080-reliance-on-working-decisions.md)).

### Service records

A section that does not apply says so and why, and one not known yet says `Unknown:`; only an empty one fails. Other sections may sit between, and several apps may name one record. The check does not test that a section is true ([ADR 0100](../../decisions/0100-recording-a-system-s-integration.md), [`doc_records.py`](../../../tools/doc_scripts/doc_records.py)). The shape of `doc:` is [the catalog rules'](../engineering/ci/gates.md#app-catalog-rules).

## Moved-file check

[`check_moved_files.py`](../../../tools/doc_scripts/check_moved_files.py) takes every file `git log` shows was renamed or deleted and is no longer anywhere, and looks for those names in every tracked or new text file except `tools/tests/`. Left out: a name another tracked file still has, a name with no extension, and `conf.yaml` or `conf.yml`, which containers create at run time.

| Where the old name is | Result |
| :--- | :--- |
| Outside `docs/decisions/` | Fails, giving the new path or saying it was removed |
| In a decision revision | The name stays; its first mention needs `(renamed: new)`, `(removed)` or `(removed; replaced by: new)` after it. A link to the current file stands in, and a table row needs none ([editing a revision](../../decisions/README.md#editing-a-record)) |

It checks the whole tree against the whole history on every run, so a reference that went stale is caught by the next run. CI fetches the history (`fetch-depth: 0`); in a shallow clone the check says so and passes.

## Retired-number check

[`tools/doc_scripts/check_retired_numbers.py`](../../../tools/doc_scripts/check_retired_numbers.py), a local pre-commit hook like the
drift check, so CI runs it in `pre-commit-checks`. A decision number is
retired when its lineage was merged into another (it is that lineage's
`former_ids`), or when its record left the set and was listed in
[`retired-numbers.md`](../../decisions/retired-numbers.md). Nothing redirects it, and the
drift check reads link targets, not text, so a stale
number written as text passed it. This reads every tracked or new text file,
code, workflows and config included, and fails on:

- `ADR NNNN` or `ADR-NNNN` for a retired number, and each number of a list or
  range after `ADRs` (`ADRs NNNN, NNNN and NNNN`, `ADRs NNNN through NNNN`);
- a link whose visible number is retired, bare (`[NNNN](...)`) or with a name,
  whatever it points to.

The error gives the line and the number to use. A bare number with no `ADR` before it is not read.

Left out: a `former_ids` field, the `Formerly ADR-...` the
generated indexes print, the hyphenated id inside a markdown fence (a schema
example uses arbitrary ids), and `tools/tests/doc_scripts/`, whose fixtures
use arbitrary numbers.

A reference inside a frozen section of an `accepted` record
(see the [accepted records check](project-checks.md#accepted-records-check)) is fixed like any
other, but the commit that fixes it carries an `Editorial-Fix: <path>` trailer
or the `project-checks` job fails the pull request. The error says so. The
hook cannot tell that the trailer is there, and does not need to: it fails
until the number is fixed.

It reads the working tree only, so it works in a shallow clone.

## Command-block check

[`tools/doc_scripts/check_command_blocks.py`](../../../tools/doc_scripts/check_command_blocks.py), a local pre-commit hook like the
drift check, so CI runs it in `pre-commit-checks`. It holds the fenced blocks
of every tracked or new markdown file outside `docs/decisions/` to the part of
[`AGENTS.md`](../../../AGENTS.md#command-blocks-for-the-operator) a script
can decide:

| Fails on | In |
| :--- | :--- |
| A fence that names no language | Every fence |
| A `<placeholder>`, a `{{ variable }}` or a bare `...` where a value goes | Shell fences (`sh`, `bash`, `shell`) |
| A second `# [n/m]` segment | Shell fences |
| A command that waits for input with a command after it | Shell fences |
| A literal value assigned to a secret-named variable, such as one ending `_TOKEN` | Shell fences |
| `curl -u` or `--user` | Shell fences |

Comments are not read, apart from the segment markers, and a `text` fence holds
a usage synopsis or output that nobody pastes. The commands it knows to wait
for input are `read`, `openbao_utils.shell` and `unseal`, an interactive `ssh`
or `sudo -i`, `gpg` key generation and `docker run -it`; a `read` fed by a pipe
or a redirection is not one. Whether a value is secret, where a file lands and a
password prompt of `sudo` or `ssh` are left to review. It reads the working tree
only, so it works in a shallow clone.

## Mermaid render check

The other checks read a diagram as text. [`check_mermaid.py`](../../../tools/doc_scripts/check_mermaid.py) renders every `mermaid` block of every tracked `.md` file, leaving out one quoted inside a longer fence ([ADR 0078 (Diagram render check)](../../decisions/0078-diagram-render-check.md)).

- **Renderer:** the pinned `mermaid-cli` image (`MERMAID_CLI_IMAGE` in the module), the block on stdin, no network, no capabilities. Renovate bumps the tag there, and the [image tag check](../engineering/ci/image-tag-check.md) reads it there.
- **CI:** the `mermaid-check` job, when a markdown file or the module changed. It passes the pull request's base commit as `--base`, so it renders the blocks the pull request adds or changes, and every block when the module changed. It uses the runner's `python3` and Docker, and is [required directly](../engineering/ci/pipeline.md#requiring-checks-before-merge).
- **Replay:** `land_series.jobs mermaid-check` runs the check with `--base` set to the commit before the pull request, once per pull request, when the `mermaid_check` filter is true for it, and is reported not run when Docker is absent or cannot run the image.
- **Only changed blocks:** with `--base REV`, a block is rendered only when no tracked `.md` file at `REV` holds a block with the same text. A render depends on nothing but the pinned image and the block's text, and the check passed on `REV` when it landed, so a block `REV` holds renders as it did; a block moved to another file, or in a page whose prose changed, is not rendered again. One that `REV` held only quoted inside a longer fence is not a block there, so it is rendered. Every block is rendered when `REV` is not a commit, or when `check_mermaid.py` differs at `REV`, so an image bump is tried against every diagram, and without `--base`.
- **No pre-commit hook:** `pre-commit-checks` runs every hook on every file, so one would pull the image and render every diagram on pull requests that touch no docs.

To check before pushing, with Docker available:

```bash
cd tools && python3 -m doc_scripts.check_mermaid
```

Or only the blocks a branch adds or changes, against the commit it branched from:

```bash
cd tools && python3 -m doc_scripts.check_mermaid --base origin/main
```

| Result | Meaning |
| :--- | :--- |
| exit 0 | every block checked renders; it may still read badly, and GitHub uses its own Mermaid version, so look at a changed diagram rendered |
| exit 1 | each failing block is listed with file, line and the renderer's first message |
| exit 2 | Docker could not run the image, so no block was judged |
