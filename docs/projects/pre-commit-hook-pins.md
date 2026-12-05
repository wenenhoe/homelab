---
id: PROJ-pre-commit-hook-pins
title: "Pre-commit hook pins"
type: project
status: building
blocked: false
summary: "Pin every pre-commit hook repository to a commit SHA and every docker hook's image to a digest, have Renovate move both in a reviewed pull request, and fail a pull request that adds an unpinned hook, then accept the decision."
decision: ADR-0096/0
allowed_paths:
  - .github/renovate.json5
  - .config/.pre-commit-config.yaml
  - tools/ci/gates/hook_pins.py
  - tools/tests/ci/gates/test_hook_pins.py
  - tools/tests/ci/scan/test_gitleaks_range.py
  - docs/topics/engineering/pre-commit.md
  - docs/topics/engineering/ci/renovate.md
  - docs/topics/engineering/ci/gates.md
  - docs/topics/engineering/hosted-sessions.md
  - docs/topics/engineering/delivering-a-series.md
  - tools/ci/provenance/registry.py
  - .github/detect-changes-filters.yml
  - docs/topics/engineering/ci/image-provenance-check.md
  - docs/topics/README.md
sweep_terms:
  - untagged image
  - bump moves both
---

# Pre-commit hook pins

Puts the hook pins into practice as [ADR 0096 (Pre-commit hook pins)](../decisions/0096-knowing-the-pre-commit-hooks-that-run-are-the-reviewed-ones/revision-000.md)
decides. It is staged because the order matters: Renovate's built-in `pre-commit` manager reads a SHA as a version and
proposes wrong bumps, so the manager that replaces it has to be in place before any hook is pinned, and the check that
keeps the pins honest can only pass once they exist. Each stage is one pull request.

## Scope

- The Renovate side in `.github/renovate.json5`: a regex manager on the `github-tags` datasource for `repo:`/`rev:`
  pairs, the package rule that turns the built-in manager off for hook repositories while keeping its handling of
  `additional_dependencies`, `pep440` versioning for `shellcheck-py/shellcheck-py`, a manager for the three image
  entries that reads and writes the digest, and the exclusion of the symlinked `.pre-commit-config.yaml` so each pin is
  read once.
- The pins in `.config/.pre-commit-config.yaml`: every `rev:` as a full SHA with its tag in a comment, and an `entry`
  on `dclint-docker`, `hadolint-docker` and `actionlint-docker` naming the image as `name:tag@sha256:digest` followed by
  the command the manifest ran (`hadolint` for the last of them).
- A stdlib-only check beside the other gates, unit-tested, and the hook that runs it.
- The topic docs for the resulting behaviour, and the two statements the pin makes untrue: the `hadolint-docker` line of
  "Where it differs from CI" in `hosted-sessions.md`, and the comment above `actionlint-docker` in the config that says
  one Renovate bump moves the hook and its image.

Not in: showing that a pinned commit or image is what its publisher released
([ADR 0107 (Pinned artifact provenance)](../decisions/0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md)
decides that for images), and the Bats pins in `tools/ci/shell_tests/pins.txt`, which are pinned already.

## Decision

[ADR 0096 (Pre-commit hook pins)](../decisions/0096-knowing-the-pre-commit-hooks-that-run-are-the-reviewed-ones/revision-000.md),
`approved`. The Docker spike and the Renovate dry run it needed are recorded in its Context.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Renovate reads hook pins | Done | `renovate.json5` carries the `repo:`/`rev:` manager, the package rule that disables the built-in manager for `github-tags` dependencies of the pre-commit manager, the `pep440` rule for `shellcheck-py/shellcheck-py`, and the exclusion of the symlink; it passes `renovate-config-validator --strict` at the pinned Renovate version, and a test runs the manager's pattern over a config pinned as `rev: <sha> # <tag>` and gets every repository, tag and SHA, and over today's tag-only config gets none |
| 2 | The pins | Not started | Every `rev:` is a full SHA with its tag in a comment; the `yamllint` repository is named without `.git`, so the manager's template writes back the line it read; the three docker hooks carry an `entry` with the digest, and each runs and fails on a known-bad input as it did under its tag; `check-image-digests` reads the three images through the new manager, each has an entry with its tier in the provenance registry, and the provenance job's file filter includes the config; `ci.scan.gitleaks_range` finds the build for a SHA `rev:` (a test); the `hadolint-docker` line is gone from `hosted-sessions.md`, the `actionlint` comment is reworded, and `pre-commit.md` and `renovate.md` describe the pins |
| 3 | The check | Not started | `tools/ci/gates/hook_pins.py` fails a hook repository whose `rev:` is not a full SHA with a tag comment, a `docker_image` hook whose entry names an image without a digest, and an `additional_dependencies` entry without an exact version, with a unit test and a control for each rule that passes without it; a `pre-commit` hook runs it in `pre-commit-checks`; `gates.md` describes it |

Stage status is `Not started`, `In progress`, or `Done`.

### Why this order

Stage 1 changes nothing that runs: the new manager matches no line until a `rev:` is a SHA, and the package rule only
affects dependencies Renovate reads as `github-tags`. Stage 2 then pins everything in one pull request, the change the
ADR's Consequences call the first one: it touches every `rev:` and the three entries, and rebuilds the hook-environment
cache once, since the cache key is the config file's hash. Stage 3 comes last because its own hook would fail on the
config before stage 2.

## Acceptance criteria

- [ ] Every `rev:` in `.config/.pre-commit-config.yaml` is a 40-character SHA with its tag in a trailing comment, and
      each docker hook's entry carries a digest.
- [ ] Each of the three docker hooks passes on the repository and fails on a known-bad input, the same as under its tag.
- [ ] Renovate, run in local dry-run mode at the pinned version against the pinned config, proposes for each of the
      eleven hook repositories the current tag with the SHA `git ls-remote` gives for it, peeled for an annotated tag,
      and proposes nothing for a hook that is current. It reads each pin once.
- [ ] A pull request that adds a hook on a tag, a docker hook without a digest, or an `additional_dependencies` entry
      without an exact version fails `pre-commit-checks`.
- [ ] A Renovate pull request that moves a hook pin has written the tag in the comment and the matching SHA together.
- [ ] `hosted-sessions.md` no longer says `hadolint-docker` runs an untagged image, and
      [`delivering-a-series.md`](../topics/engineering/delivering-a-series.md) names nothing the pin made stale.
- [ ] ADR 0096 is `accepted`.

## Agent handoff

Stop conditions are in [`README.md#stop-conditions`](README.md#stop-conditions); they apply without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** the Renovate version pin in `renovate.yml`, any hook other than the three docker hooks' `entry`
  and the `rev:` lines, any decision revision other than ADR 0096's own, and the Bats pins.
- **Relevant files and interfaces:** `.github/renovate.json5` (the `renovate-version` manager and
  `tools/ci/shell_tests/pins.txt` manager are the shape to follow, and
  [`renovate.md`](../topics/engineering/ci/renovate.md#image-digests) states what a digest manager needs),
  `tools/ci/images/remote.py` (which reads the docker managers), `tools/ci/scan/gitleaks_range.py` (reads the gitleaks
  `rev:` as written), `tools/tests/ci/test_stdlib_only.py` (the check imports only the standard library).
- **Required checks:** `pre-commit run --all-files`; `uv run pytest` from `tools/`;
  `renovate-config-validator --strict --no-global` from the pinned Renovate image on `renovate.json5`.

## Risks

Could cause rework or delay but blocks nothing now — no live vulnerability, incident, or exposure window
([`docs/README.md#public-repo`](../README.md#public-repo)).

- Renovate lists `.pre-commit-config.yaml` and `.config/.pre-commit-config.yaml` as two package files. If excluding the
  symlink does not stop the second read, a bump writes the same line twice or conflicts with itself, and stage 1 needs
  another way to read the pin once.
- Hook bumps no longer bring the hook's image with them, so a hook repository and its image can sit on different
  versions until each has its own pull request. The `pre-commit hooks` group keeps them in one pull request when they
  update together.
- The first stage 2 pull request rebuilds the hook-environment cache for every CI job once.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
