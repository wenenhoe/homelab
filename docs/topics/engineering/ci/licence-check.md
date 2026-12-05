# CI Licence Check

Check that the licence of every pinned dependency is one the repository may adopt, and still the one on record. How it fits the pipeline is in [CI: PR Checks](pipeline.md).

The rule is [ADR 0090 (Adopted software licences)](../../../decisions/0090-licences-of-adopted-software/revision-000.md): software the repository deploys, installs or runs in its tooling and CI carries an OSI-approved licence, read from the upstream source repository the pin comes from. Copyleft is allowed, a licence file that is not recognised counts as not approved, and a hosted service the repository consumes without running its code is outside the rule.

| Runs in | When |
| :--- | :--- |
| the `licences` job of `pr-checks.yml` | a PR changes the checker, its registry or a file that can hold a pin; [required directly](pipeline.md#requiring-checks-before-merge). It reads the sources only of the pins the PR adds or moves to another version |
| `check-licenses.yml` | [on a schedule](scheduled-jobs.md) and on demand. It reads the source of every pin, so a licence file that changed on an upstream's default branch shows before the release that carries it |

To run it by hand (standard library only, no token), from `tools/`. `--base` names the revision to compare the pins with, and `--all` reads every pin's source:

```bash
python3 -m ci.licenses.verify --base origin/main
```

## What a run checks

1. **Coverage.** Every pin the tree holds has a registry entry, and every entry has a pin. A pin with no entry has no licence on record, and an entry with no pin is evidence about nothing.
2. **Approval.** Every entry's SPDX expression is OSI-approved. Each side of an `OR` is judged, so an expression with one side that is not approved fails. The approved set is the `isOsiApproved` licences of the SPDX licence list, in [`osi.py`](../../../../tools/ci/licenses/osi.py).
3. **The record is still true,** for each pin that is new or at another version than on the base: what its publisher states now equals the entry.

The weekly run asks the third question of every pin. A failure of any of them fails the run, an unreachable source included, and a failed scheduled run is reported the way the other weekly checks are: GitHub emails it to the person who last changed the schedule. A licence that could not be read has not been shown to be the one on record.

## The pins

[`pins.py`](../../../../tools/ci/licenses/pins.py) finds each kind of pin the way the tree writes it:

| Kind | Found in | Named |
| :--- | :--- | :--- |
| image | every reference the [image tag check](image-tag-check.md) lists | the repository, with no host for Docker Hub and no `library/` for an official image |
| binary | the entries of the [release checksum check](release-checksum-check.md) | that entry's name |
| python | `uv.lock`, for each package taken from an index | the lock file's name for it |
| provider | `.terraform.lock.hcl` under `tofu/` | `namespace/type` |
| hook | `.pre-commit-config.yaml` | `owner/repository` on GitHub |
| collection | `requirements.yml` under `ansible/` | its Galaxy name, or `owner/repository` for one taken from git |
| action | `uses:` under `.github/`, for a step held by a commit | `owner/repository`, whatever path a step uses inside it |

A new pin of any kind needs an entry before it merges: a test fails for one without. Software an image carries beyond what its pin names, and what an operator installs on a machine of their own, is not a pin.

## The registry

[`registry.py`](../../../../tools/ci/licenses/registry.py) holds one entry for each pin: its SPDX expression and where it was read.

- **A file source** is the licence file on the default branch of the upstream repository the pin comes from, named by its `raw.githubusercontent.com` URL at `HEAD`. [`texts.py`](../../../../tools/ci/licenses/texts.py) reads the text in it as one of the common licences, and the licences it finds must be the ones the entry names. A dual-licensed project names a file for each. A text that is not one of the known texts is not identified, and fails.
- **A package source** is the index's metadata for the locked version. It states the licence as an SPDX expression, a name or a classifier, so the entry records what the metadata says (`published`) beside the expression it stands for (`spdx`), and the run compares what is published. A package that changes how it words its licence fails until the entry is read again. Metadata that says `PSF-2.0` or `PSF` is recorded as `Python-2.0`, the identifier OSI approved for the same licence.
- **An image with no licence file in its own repository** is read from the project it packages. `ubuntu/squid` and `ubuntu/bind9` are built from repositories that carry none, so they are recorded against Squid's and BIND's own files.
- **An exception** is software the rule does not cover. The decision names two, the Minecraft server `itzg/minecraft-server` downloads and the Windows guest operating system, and a test fails for a third. Adding or removing one is a revision of the decision, not an entry.

The licence a file carries is recorded as the file words it, so a GNU licence is `GPL-3.0` and not `GPL-3.0-or-later`: the text cannot say which. A package's own metadata can, and its entry follows it.
