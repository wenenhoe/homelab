---
id: ADR-0108
revision: 1
type: adr
title: Which images a deploy runs and where they come from
short: Images a deploy runs
solution: Every image reference carries its digest, a digest refresh or patch bump of a pinned image merges into maintenance unattended when the rule names its class and a check of its release notes finds nothing, the first digest and every larger change are reviewed, a deploy pulls an image only when it is absent from the host, and an image moves from Docker Hub to GHCR only for a gain shown for that image
summary: How a deploy is made to run exactly the container images its commit names, so an image changes only in a pull request that says so, which of those pull requests may merge into maintenance without a person, and how the registry an image is pulled from is chosen.
topic: deployment-platform
status: working
supersedes: 0
former_ids: [ADR-0083, ADR-0085]
---

# 0108. Which images a deploy runs and where they come from

## Problem

A deploy of a commit that does not touch an image's line can still change which image a
host runs. The compose files name images by tag, a tag is a name its publisher can point at a
new image whenever it likes, and the deploy pulls every image before it brings a stack up.
Two deploys of the same commit can therefore run different images, and the first the
maintainer hears of a new image is a notification sent after the fact.

Most images the repository deploys come from GHCR and the rest from Docker Hub. A move between
them touches every place a reference is written, and a publisher that pushes to both makes
the choice look free. Two reasons for moving were in circulation, a changelog link Renovate can
derive and a statement that the digest is the publisher's, and neither had been checked image
by image.

What has to be true: the image a host runs is a function of the commit deployed, an image
changes only in a pull request that shows the change, and the maintainer is told of a new image
by that pull request rather than by a separate monitor. Each image's registry is chosen for a
property it gains there, the property is shown for that image, and an image stays where it is
when nothing is shown.

## Context

A digest-refresh pull request carries no release notes, since the tag is the same, so reading it
adds nothing a check cannot read. It edits many files at once (one refresh touched 61), and it
edits the same line a version bump of that image edits, so two such pull requests open together
conflict until one is rebased by hand. Renovate's pull requests target `maintenance`, and
promoting `maintenance` to `main` is the maintainer's own pull request
([ADR 0076 (Branch separation)](../0076-keeping-what-production-runs-apart-from-work-in-progress/revision-000.md)),
so an unattended merge into `maintenance` reaches no host until that promotion.

Checks run on a pull request into `maintenance` as on one into `main`, and the rulesets of both require the
checks [`pipeline.md`](../../topics/engineering/ci/pipeline.md#requiring-checks-before-merge) marks required
(the `maintenance-and-develop` ruleset holds those eighteen, read from GitHub). That ruleset's bypass list is
the Admin role and one GitHub App, which `renovate.md` names as the Renovate app, both always, so either can
merge into `maintenance` without a check. A change to a
pin queues, by path, the Molecule roles that read the file, the boot test of the app whose compose file it is,
the build of a changed Dockerfile and, for any file that can pin an image, the provenance and licence checks,
which fail a digest its publisher has not signed or attested. Of the 54 files outside Molecule scenarios that
hold a pin, six are read by no job that runs the image: `docker/minecraft/compose.restore.yaml`,
`docker/minecraft/compose.upgrade.yaml`, `tools/ci/provenance/verify.py`, `tools/cloud_session/apt_proxy.py`,
`tools/openbao_utils/scripts/snapshot-pull.sh` and `snapshot-push.sh`. The boot test of an app built from the repository's own Dockerfile removes the digest from
its compose file, so a refresh of a consumer's pin of a self-built image is covered by the Dockerfile build
and the provenance check, not by running the pinned digest.

The repository setting that allows auto-merge is on. It applies to every pull request, and the rulesets still
decide when one may merge: `main`'s refuses every update to anyone off its bypass list.

**Threat model.** The adversary is a publisher, or someone who has taken over a publisher's account,
who pushes a new image under a tag already pinned or writes a release note. The asset is what a host
runs. The release notes of a pull request are written by that adversary, so a check that reads them
can only stop a merge, never allow one.

## Decision

- **Every reference is pinned.** Each image reference the repository deploys or runs in CI is
  written `name:tag@sha256:digest`: compose files, Dockerfile `FROM` lines, Ansible variables,
  Molecule image files and the pins in scripts and units. The tag stays for people and for
  Renovate's version comparison; the digest decides what runs.
- **Renovate maintains the pins.** `docker:pinDigests` makes it open one pull request that pins
  everything, and then a pull request that moves a digest when a tag is rebuilt or a version
  changes. Every custom regex manager for a docker image reads and writes the digest. Pin and
  digest-refresh pull requests are grouped and open in the Monday and Thursday run.
- **The first digest is reviewed.** The pin pull request is never merged unattended, because the first
  digest is the registry's at that moment, not necessarily what a host is running.
- **Two classes of pull request may merge unattended.** A digest refresh of an unchanged tag and a patch
  bump of a pinned docker image. The class is named by a Renovate package rule, which labels the pull
  request `automerge-candidate`; Renovate's own `automerge` stays off for them. A workflow on
  pull requests to `maintenance` reads a labelled pull request and either enables GitHub's auto-merge
  for it or labels it `needs-manual-review`. It enables auto-merge only when the author is the Renovate
  app, the label is the rule's, the release notes in the body carry no flag of the
  [`renovate_merge`](../../topics/engineering/ci/renovate.md) scan, and, for a digest refresh, no line of
  the diff changes a tag. GitHub then merges it when the required checks pass. The workflow acts with the
  run's own `GITHUB_TOKEN` and never with the Renovate app's token, since the app is on the ruleset's bypass
  list and an actor on it can merge before the checks pass.
- **A pull request that changes a pin no job runs is reviewed.** The workflow labels `needs-manual-review` a
  pull request whose diff touches a file on a committed list of the files that hold a pin and are read by no
  job that runs the image, so the merge it would enable has no run behind it. A digest refresh is exempt for a file whose new references a changed file a job does run carries too, since the pull request's checks then run that digest. A test fails when a file that
  holds a pin is on neither that list nor the watch set of a job that runs it.
- **Everything else is reviewed.** A minor or major bump, a pre-release minor, a group that must move
  together or carries a check the notes ask for, and any pull request labelled `needs-manual-review` are
  merged by the maintainer. A package rule labels `needs-manual-review` the version updates, never the digest
  refreshes, of the services whose upgrade is a step of its own: OpenBao, rclone, step-ca, step-cli, LLDAP
  and the Beszel hub and agent.
- **The scan only stops a merge.** What may merge unattended is set by the rule's class and the label it
  adds; no text of a pull request body adds a pull request to the class.
- **A deploy pulls only what is absent.** Both compose pull tasks use `policy: missing`. A
  reference that changes in a pull request is a new reference and is pulled; one that does not
  change is never replaced. This needs Docker Compose 2.22 or later on every host, which the
  role asserts before pulling.
- **Self-built images are pinned too.** A consumer of `ghcr.io/wenenhoe/*` pins the digest of
  the published image, and the scheduled same-tag rebuild reaches hosts as a Renovate
  digest-refresh pull request like any other. `ci.images.registry` reads the tag from a pinned
  reference and ignores the digest. The CI boot test builds a changed Dockerfile under the tag
  alone and removes the digest from its deployed copy of the compose file, so the stack runs the
  local build.
- **An unpinned reference is a recorded exception.** A reference that has to float is listed in
  a committed allowlist with its reason, and a check fails any other reference without a digest.
- **`diun` is retired.** The maintainer learns of a changed image from the promotion pull request
  that carries it into `main`, before a host takes it, which was `diun`'s one job. Its container, its
  Docker API proxy, its volume and its secrets are removed.
- **The weekly tag check follows the pin.** `check-image-tags` asks the registry for the digest a
  reference pins, so a registry that deleted it fails the run even if the tag still resolves. The
  image inventory it prints keeps `ref` free of the digest and lists the digests beside it.
- **Provenance is decided separately.** Whether a digest is shown to be the publisher's is
  [ADR 0107](../0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md), and it is not a
  precondition for pinning.
- **A registry move needs a gain, shown for that image.** An image moves from Docker Hub to GHCR
  only when reading both registries shows that the GHCR copy has a statement ADR 0107 can verify
  and the Hub copy lacks, or a source label that a `sourceUrl` rule is shown not to supply, and
  that the two copies are one build or the GHCR copy is the one the publisher's statement covers.
- **No image moves now.** Each Hub image stays.
- **A statement shown for the Hub copy is as good as one for GHCR.** Provenance is not a reason to
  move an image whose Hub copy is signed or attested.
- **The repository's own images stay on GHCR.** They are built and pushed by its workflows and
  attested there.
- **A new image is pulled from the registry its publisher runs and signs on,** and from Docker Hub
  only when that is the only one, or the publisher's statement covers it there.

## Alternatives considered

- **Tags only, with a monitor that reports a changed image after the fact.** The earlier position,
  and `diun` was that monitor. It tells the maintainer once a host may already have taken the image.
- **Pull always, pinned by the compose file's tag.** Two deploys of one commit can differ.
- **Move images to GHCR for a changelog link or for provenance without checking each image.** Neither
  reason held up image by image, so the rule requires the gain to be shown.
- **Merge every digest refresh and patch bump by hand.** The earlier position. A refresh has nothing to
  read, and the hand merge is where two pull requests for one line are rebased into a rollback.
- **Renovate's `automerge` on the classes.** It is fixed per rule and cannot read the release notes, so
  it has no way to stop a patch bump whose notes announce a break.
- **Let the scan of the notes decide what merges.** The notes are the adversary's text, so a clean scan
  would be a way in.

## Assumptions

- **Claim:** a run's `GITHUB_TOKEN` with `pull-requests: write` and `contents: write` may enable
  auto-merge on a pull request the Renovate app opened into `maintenance`.
  **Breaks if wrong:** the workflow cannot enable it, and the classes stay manual until an identity that
  is off the bypass list is given the right.
  **Checked by:** one trial pull request.
- **Claim:** the `renovate_merge` scan returns no flag for a body without release notes and one for each
  body whose notes it would flag in `summary`.
  **Breaks if wrong:** the workflow merges a pull request the maintainer's own tool would have held.
  **Checked by:** the workflow's first runs, which label a pull request with what it would have done and
  enable nothing, compared with `renovate_merge summary` on the same pull requests.

## Consequences

- Every host needs Docker Compose 2.22 or later, which the role asserts.
- A publisher that rebuilds a tag often produces refresh pull requests that merge without a person,
  so the noise is in the history of `maintenance` and no longer in the maintainer's queue.
- The promotion pull request into `main` is where a changed image is seen, so a refresh that merged
  unattended is read there, with the rest of what moved.
- A refresh and a version bump of one image no longer wait on a hand rebase: the refresh merges on its
  own, and Renovate recomputes the bump from the new base.
- Self-built images take part in the same flow as any other image.
- What runs now is in [`renovate.md`](../../topics/engineering/ci/renovate.md).

## Invariants

- A reference the repository deploys is either pinned to a digest or listed as an exception with a
  reason.
- A deploy never replaces an image that is already present under the reference the commit names.
- An image on a host changes only in a merged pull request that changes its reference.
- The tag in a pinned reference is the version a person reads; no check reads meaning from a digest.
- An image's registry is the one its reference names, and a pinned digest is the one that registry
  serves for that reference.
- A move between registries is a reviewed pull request that shows what the image gains.
- A pull request merges unattended only into `maintenance`, never into `main`, and only after the
  required checks pass.
- A pull request merges unattended only if the package rule for its class says so; no text in its body
  or in an upstream's notes can add it to a class.
- A digest refresh never changes a tag.
- A pull request merges unattended only if no file it changes is on the list of pins no job runs.
- The identity that enables an unattended merge is not on the bypass list of the ruleset it merges under.

## Non-goals

- Signatures, attestations or provenance for container images, and any claim that a digest is the
  publisher's ([ADR 0107](../0107-knowing-a-pinned-artifact-is-the-publishers/revision-000.md)).
- Rate limits, pull quotas or availability of either registry.
- Vulnerability assessment of the images
  ([ADR 0071](../0071-assessing-the-vulnerabilities-of-deployed-container-images/revision-000.md)),
  which keeps reading the inventory's `ref`.
- Moving Renovate to its own branch
  ([ADR 0076](../0076-keeping-what-production-runs-apart-from-work-in-progress/revision-000.md)).
- Unattended merges of anything but a pinned docker image's digest refresh and patch bump: GitHub
  Actions, Python dependencies, pre-commit hooks and the pinned release downloads stay with the maintainer.

## Reconsideration triggers

- Renovate stops reading or writing a digest for a regex manager.
- A publisher whose images the repository runs rebuilds a tag often enough that the history of
  `maintenance` is mostly refreshes.
- Image signatures or attestations become a basis for accepting a digest.
- A publisher of a Hub image begins to push to GHCR, or signs differently on one registry than on the
  other, or a Hub image's label changes so that Renovate's link for it changes.
- ADR 0107's registry shows a Hub image as *unsigned* where a GHCR copy of it is not.
- An unattended merge reaches `main` or a host without the maintainer's promotion.
- A merged refresh or patch bump is reverted for a fault its required checks should have caught.

If it is unclear which side a change falls on, treat it as material.

## Revision notes

Revision 0 never merged a pull request without a person, so a refresh needed a hand merge and, when
a version bump of the same image was open, a hand rebase. This revision lets a digest refresh and a
patch bump of a pinned docker image merge into `maintenance` unattended, under a class named in
Renovate's configuration and a veto by the release-notes scan. The pin pull request, minor and
major bumps and every group that moves together stay reviewed, and no other decision point changes.
