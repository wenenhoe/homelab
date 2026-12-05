---
id: ADR-0096
revision: 0
type: adr
title: Knowing the pre-commit hooks that run are the ones that were reviewed
short: Pre-commit hook pins
solution: Each hook repository is pinned to a full commit SHA with its tag in a comment, each docker hook's image is pinned by digest in the config, and Renovate moves both in a reviewed pull request
summary: How the pre-commit hook code and the images hooks pull are made to be the ones a commit names, so they change only in a pull request that shows the change.
topic: security-hardening
status: approved
related: [ADR-0064, ADR-0107, ADR-0108]
---

# 0096. Knowing the pre-commit hooks that run are the ones that were reviewed

## Problem

The pre-commit config names each hook repository by a tag. A tag is a name its publisher can point at other code whenever it likes, so two runs of the same commit can run different hook code. The hooks run in CI with the pull request's full history and a read token, and the jobs that warm the hook-environment cache write what they built, including the `gitleaks` binary the range scan reuses, into a cache every later job restores. A hook that changed under an unchanged tag therefore runs in CI and leaves its build behind for the jobs after it.

[ADR 0108 (Images a deploy runs)](../0108-which-images-a-deploy-runs-and-where-they-come-from/revision-000.md) pins every image the repository runs in CI by digest, and GitHub Actions are pinned by commit SHA. The hook repositories, and the images some of their hooks pull, are the part of CI's inputs that neither covers.

What has to be true: the hook code and hook images that run at a commit are the ones the commit names, and they change only in a pull request that shows the change.

## Context

- **What is pinned today.** Eleven hook repositories, each by `rev:` set to a release tag. The `ansible-lint` override and the local hooks install their Python dependencies at exact versions.
- **Three hooks run a container image**, and the image is named by the hook repository's own manifest at the pinned revision, not by the config. Read from those manifests: `dclint-docker` runs `zavoloklom/dclint` at a tag, `actionlint-docker` runs `docker.io/rhysd/actionlint` at a tag, and `hadolint-docker` runs `ghcr.io/hadolint/hadolint` with no tag at all, so the pinned `rev:` does not decide which hadolint runs.
- **The entry override was tried.** A copy of the config gave each of the three hooks an `entry` of its image as `name:tag@sha256:<index digest>`, and for `hadolint-docker` the command `hadolint` after it, and pre-commit 4.7.0 ran it against the Docker daemon of a cloud session. Each digest is a multi-architecture image index that holds `linux/amd64` and `linux/arm64`. Over the whole repository each hook passed under the tag and under the digest. Over a file with known faults (a duplicate port in a compose file, an untagged `FROM` and an `apt-get install` without `-y` in a Dockerfile, an unknown key and a bad expression in a workflow) each hook failed under both with the same output, line for line. A wrong digest made the hook fail with exit 125 and a `not found` from the registry, so the digest in the config is what decides the image. The `ghcr.io/hadolint/hadolint:v2.15.1` tag exists and is the image the untagged name resolved to when tried, so `hadolint-docker` gets the same tag as the other two.
- **pre-commit accepts a commit SHA as `rev:`.** It clones the repository at that commit and records it under the SHA. `ci.scan.gitleaks_range` reads the `gitleaks` rev from the config as written, so a SHA there reaches the cache lookup unchanged.
- **How Renovate reads a pinned hook.** Run locally at the pinned Renovate version against a test config, its `pre-commit` manager reads `rev: <sha> # v6.0.0` as a dependency whose version is the SHA and ignores the comment, so it has no tag to compare against. Against the live API, with a token, on a copy of the config pinned to SHAs, it then proposed `v3.4.0` and `v6.0.0` for a `pre-commit-hooks` pin at `v6.0.0` and a minor bump for `hadolint` at its current tag, so it cannot keep such a pin current. The same run read exact-version `additional_dependencies` on a hook that states `language: python` and found newer releases on PyPI.
- **The custom manager was tried.** On a copy of the config with every hook pinned one release behind, the regex manager of the Decision, run in Renovate 45.11.2 in local dry-run mode with a read-only token, proposed the current tag and its SHA for all eleven hook repositories. Each SHA equals what `git ls-remote` gives for the tag, peeled for the annotated tags of `gitleaks` and `pre-commit-dclint`. Two things the run showed are in the Decision: `shellcheck-py` tags have four components, which Renovate's default `semver-coerced` versioning treats as unstable and never offers, and the root `.pre-commit-config.yaml` is a symlink to `.config/.pre-commit-config.yaml` that Renovate lists as a second package file.
- **A precedent for tag and SHA moving together.** `tools/ci/shell_tests/pins.txt` holds a repository, release tag and commit SHA on one line, and a Renovate regex manager on the `github-tags` datasource moves them as a pair, with `ci.shell_tests.pins` checking the pairing. Its comment records that where the datasource cannot supply a new tag's SHA the bump is made by hand.
- **What a SHA shows.** It fixes the content that runs. It does not show the content is what the hook's publisher meant to release; that is the question [ADR 0107 (Pinned artifact provenance)](../0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md) and [ADR 0107 (Pinned artifact provenance)](../0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md) answer for their own inputs.

**Threat model.** The adversary can move a tag in a hook repository, or in the namespace a hook's image comes from, and cannot make a commit SHA name different content. The assets are what CI can reach (a read token, the pull request's history) and the shared cache that later jobs restore. The attack path is a hook run on an unchanged commit that pulls the moved tag. Pinning removes that path for an unattended run; the one that remains is a pull request that moves a pin to the adversary's revision, which is reviewed like any other bump.

## Decision

- **Hook repositories.** Every `rev:` is a full 40-character commit SHA with the release tag in a trailing comment (`rev: <sha> # v6.0.0`).
- **Hook images.** The config overrides the `entry` of each `docker_image` hook with the image pinned as `name:tag@sha256:digest` followed by the command the manifest ran, so the config decides which image runs. The tag stays for people and for Renovate's version comparison.
- **Renovate maintains both.** A custom regex manager on the `github-tags` datasource reads each `repo:`/`rev:` pair, takes the tag from the comment as the version and the SHA as the digest, and writes both back. The built-in `pre-commit` manager's handling of hook repositories is turned off, because it would read the SHA as a version; its handling of `additional_dependencies` stays. The image entries are tracked as the other images are in [ADR 0108](../0108-which-images-a-deploy-runs-and-where-they-come-from/revision-000.md), by a manager that reads and writes the digest. `shellcheck-py/shellcheck-py` gets `pep440` versioning, since its four-component tags are otherwise never offered. The symlink `.pre-commit-config.yaml` is excluded from the manager's file patterns, so each pin is read from `.config/.pre-commit-config.yaml` once. Pull requests keep the existing `pre-commit hooks` group and are not automerged.
- **A check keeps the pins honest.** A stdlib-only check under `tools/ci`, unit-tested ([ADR 0064 (CI and doc check code)](../0064-where-the-code-behind-ci-and-documentation-checks-lives/revision-000.md)), fails a hook repository whose `rev:` is not a full SHA with a tag comment, a `docker_image` hook whose entry names an image without a digest, and an `additional_dependencies` entry without an exact version. The image digests also go through the existing image pin and provenance checks, whose scope grows to the pre-commit config.

## Alternatives considered

- **Keep tags and run `pre-commit autoupdate --freeze` by hand.** Pins the repositories on the day it is run and leaves nothing to keep them current or to catch an unpinned hook added later.
- **Rely on Renovate's built-in `pre-commit` manager to pin and bump SHAs.** It reads the SHA as the version and ignores the tag comment, so it has nothing to follow, and on a lookup it proposed wrong versions.
- **Pin only the repositories and leave the images to the manifests.** Leaves `hadolint-docker` free to run any image published under its name, and the other two on tags.
- **Replace the docker hooks with local hooks installed from a pinned release.** Removes the manifest's say over the image, at the cost of an install step per hook that the three hooks' publishers already provide as an image.
- **Mirror the hook repositories.** A repository to run and keep current, to defend against a risk a SHA already covers.

## Consequences

- The first pull request touches every `rev:` and the three image entries, and later ones arrive grouped, as they do now.
- An image override decouples the image from the hook repository's revision. `actionlint`'s own comment that one bump moves both stops holding, and a bump of the hook repository no longer brings its image with it.
- The hook-environment cache key is the config file's hash, so the change rebuilds the cache once.
- [`pre-commit.md`](../../topics/engineering/pre-commit.md) and [`renovate.md`](../../topics/engineering/ci/renovate.md) describe the resulting behaviour once it is built.

## Invariants

- No hook repository is named by a tag alone, no `docker_image` hook runs an image without a digest, and no `additional_dependencies` entry lacks an exact version.
- A pin changes only in a pull request.

## Non-goals

- Showing that a pinned commit or image is the one its publisher released. Where a publisher offers a signature or attestation, [ADR 0107](../0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md) already decides how that is checked for images.

## Validation

The check in Decision runs in `pre-commit-checks` on every pull request, and the Docker spike and the Renovate dry run recorded in Context are what took the revision from `working` to `approved`.

## Reconsideration triggers

- Renovate's `pre-commit` manager learns to follow a tag comment on a SHA pin, which would remove the custom manager.
- A hook publisher starts signing its releases, which would let the SHA be checked against a statement as images are.
