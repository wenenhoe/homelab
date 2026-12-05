# CI Image Provenance Check

Check that each pinned image digest is one its publisher signed or attested.
How it fits the pipeline is in [CI: PR Checks](pipeline.md); the scheduled-job
overview is in [`scheduled-jobs.md`](scheduled-jobs.md).

Every deployed image is pinned as `name:tag@sha256:digest`, which shows an image is the one pinned, not that its publisher built it: Renovate records whatever the registry served. The check verifies each pinned digest against a statement its publisher made, with the signer fixed here, so a pull request that moves a pin to someone else's image fails whatever opened it ([ADR 0107 (Pinned artifact provenance)](../../../decisions/0107-knowing-a-pinned-artifact-is-the-publishers/revision-001.md)).

| Runs in | When |
| :--- | :--- |
| the `provenance` job of `pr-checks.yml` | a PR changes the checker, its registry or keys, or a file that can pin an image; [required directly](pipeline.md#requiring-checks-before-merge) |
| `check-image-provenance.yml` | [on a schedule](scheduled-jobs.md) and on demand, so a vanished statement or changed identity shows without a pin changing |

To run it by hand, all entries or the one named as the registry writes it (it needs `gh` with `GH_TOKEN` for attested entries and `docker` for signed ones):

```bash
cd tools && python3 -m ci.provenance.verify
```

```bash
cd tools && python3 -m ci.provenance.verify ghcr.io/wenenhoe/wastebin
```

`cosign` runs as the image `COSIGN_IMAGE` in [`verify.py`](../../../../tools/ci/provenance/verify.py) names, digest-pinned, bumped by Renovate and [tag-checked](image-tag-check.md). It stays at version 3 or later, since version 2 misses signatures version 3 finds. The container drops every capability, caches its trust root under `/tmp` and sees nothing of the tree but a signed entry's key file, read-only. Hosts only pull the pinned digest.

The cosign image is itself a signed entry, so the digest that runs the check is the one it verifies; a bad pin of it would pass. A bump of it is therefore read in review, not only by the job.

What is checked, per image repository, is in
[`tools/ci/provenance/registry.py`](../../../../tools/ci/provenance/registry.py):
one entry per repository, holding its tier and whatever that tier trusts.
The repository, the certificate identity and the key come from the entry in the
tree, never from the registry or the image being checked, so changing one is a
reviewed diff. Two entries for one repository are refused, since a digest could
then pass on either one's terms. The check itself fails when a digest is pinned under a
repository with no entry, whichever pull request added it, and a test fails when an entry
names a repository the tree does not, so a new image means a new entry.

## Tiers

| Tier | What the check does |
| :--- | :--- |
| Attested | Runs `gh attestation verify` on each pinned digest for the GitHub repository the entry names, with `--signer-workflow` for the workflow file the entry fixes and `--source-ref` for the `source_ref` it fixes. Every entry fixes a workflow, so a digest attested by another workflow of the repository fails, one a branch adds included. The images built here also fix `refs/heads/main`, so a digest from a build that ran on any other branch fails, whatever that branch's workflow says. A publisher that builds from release tags fixes a `tag_pattern` instead of a ref, since the ref moves with each version: `gh` then gets `--cert-identity-regex` for the workflow at a tag of that shape, in place of `--signer-workflow`, so a build from a branch fails. |
| Signed | Runs `cosign verify` in the container on each pinned digest, with the certificate identity and OIDC issuer the entry fixes, or with the public key committed for it under [`tools/ci/provenance/keys/`](../../../../tools/ci/provenance/keys). |
| Unsigned | Runs nothing and passes. The entry says why the publisher gives nothing to verify. |

A BuildKit attestation or an SBOM that nothing ties to an identity the
repository fixes does not lift an image out of *unsigned*: whoever can replace
an image in a namespace can replace what is stored beside it.

A signed entry's identity is written out, or is a pattern anchored from
`^https://` and a literal host to `$`. Both `cosign verify` and the library
under it match an unanchored pattern anywhere in the certificate's identity, so
an unanchored entry would accept any identity that merely contains it. An entry
with neither an identity nor a key, or with both, cannot be built, and `cosign
verify` itself refuses an identity without an issuer in keyless mode.

## When an image or its publisher changes

- **A new image** (a pre-commit hook's image in `.config/.pre-commit-config.yaml` included) needs a registry entry in the same change, *unsigned* when its
  publisher offers nothing to verify, with the reason written in the entry.
- **A bump** is checked by whichever tier the entry sets. A digest the publisher
  did not sign or attest fails, whatever produced it.
- **A publisher starts to sign**, or stops, or changes its signing identity: the
  entry's tier or identity changes in its own reviewed change, and the check
  fails until it does.
- **A Renovate bump of the cosign image** is an ordinary digest refresh: the job
  runs on it, since the file holding the pin is in the filter, and the image is a
  registry entry like any other.
- **A key-signing publisher rotates its key:** the new public key replaces the
  file under `tools/ci/provenance/keys/`, which holds exactly one key.

## The repository's own images

Each `build-*-image.yml` attests the digest it pushes with `actions/attest`, pinned to a commit, naming the image without a tag, and pushes the attestation to the registry. Only the build job holds `id-token: write` and `attestations: write`. [`test_provenance_build_workflows.py`](../../../../tools/tests/ci/provenance/test_provenance_build_workflows.py) holds the permissions and each subject; the `zizmor` hook holds the action's pin.

The compose pins for `caddy-digitalocean`, `gatus` and `wastebin` and the `molecule-dind` image pin attested digests, so their entries are *attested* for `wenenhoe/homelab`. A pin to a digest built before the workflow attested fails.

To verify a build by hand:

```bash
read -r -p 'image@digest (such as wastebin@sha256:...): ' ref && gh attestation verify "oci://ghcr.io/wenenhoe/$ref" --repo wenenhoe/homelab
```

## Which digests

Every digest the tree pins for an entry's repository is verified, found the way
[`image-tag-check.md`](image-tag-check.md) finds every pinned reference:
compose files, Dockerfiles, Ansible and the Renovate-tracked variables. A
reference with no digest has nothing to verify and is left out. The tools are
given `host/repository@digest`, never the tag, and Docker Hub images by
`docker.io`, the name its images go by.

A digest and a repository name become part of one argument to `gh` or
`cosign`, and both come from files a pull request changes. A reference that is
not a lower-case repository at a `sha256` digest fails the run before any tool
sees it. A Renovate manager that no longer matches a file also fails the run,
since a pin the collector cannot see is a pin nothing verified. An entry whose
repository has no pinned digest is reported as a notice and passes.

## A call that gets no answer

Neither tool's exit status tells a missing statement from an unanswered registry or API, so an unverified digest fails its entry, as in the [release checksum check](release-checksum-check.md) and unlike the image tag check.

- Each call is tried up to `ATTEMPTS` times with growing pauses ([`verification.py`](../../../../tools/ci/verification.py)); a missing tool fails at once.
- The release checksum check retries its `gh attestation verify` the same way.
- The run reports every digest before exiting non-zero, as `::error::` annotations naming the pinning files, and in the job summary.

## Tests

Stand-ins for `gh` and `cosign` exit 0 only for the repository, identity or issuer the real tool would accept, so an entry naming another must fail. Nothing reaches a registry or GitHub.
