---
id: EXP-ubuntu-hardening-audit
title: "Should hosts be measured against a published benchmark by an audit-only run?"
type: exploration
status: open
summary: "Whether an audit-only run of a published benchmark for Ubuntu 26.04 can report how far each host is from it, with results kept out of the repository, beside the hardening collection already in use."
topic: security-hardening
related: [ADR-0043]
---

# Should hosts be measured against a published benchmark by an audit-only run?

Hosts are hardened with `konstruktoid.hardening` by an allow-list of areas, each with its own Molecule
assertion ([ADR 0043](../decisions/0043-host-hardening-baseline.md),
[`host_hardening`](../../ansible/roles/host_hardening/tasks/main.yaml)). Nothing measures a host against
a published benchmark. Ansible Lockdown publishes benchmark content for Ubuntu releases, and a repository
for 26.04 exists although the release is not official. The question is whether to adopt its audit side,
and how, without a second hardening role owning the same settings.

## What bears on it

- **Results are not recorded here.** An audit's output says where a host falls short, which the
  [data classification](../topics/security/policy/data-classification.md#placing-information) keeps out of
  this repository. What the repository holds is the method and any ordinary change that follows.
- **Audit and remediation differ.** Ansible Lockdown publishes a remediation role and, for some releases,
  a separate audit companion that reports without changing the host. Which exists for 26.04, under what
  names and tags, has to be read from the repository.
- **The content may move.** An unofficial repository may have no tag and may change under a branch, so
  whatever is adopted is pinned by commit ([ADR 0107](../decisions/0107-pinned-artifact-provenance.md)).
- **An allow-list on purpose.** The remediation role applies a whole benchmark, so running it beside the
  collection would put two roles on the same settings. An audit that only reads does not.
- **Not examined.** Which hosts are on 26.04 now, and which Python and Ansible versions the audit needs.

## Options

1. **Audit only.** Run it against each host by hand or on a schedule, and turn a gap worth closing into an
   ordinary change to the allow-list with its Molecule assertion. No second role owns a setting, and the
   benchmark becomes the source of candidate areas.
2. **Audit and remediate.** Adopt the remediation role for hosts the allow-list does not cover. A second
   owner of settings, and content that is not yet released.
3. **Wait for the official release.** Nothing to maintain now, and no measurement until then.
4. **Do not adopt.** The allow-list stays the only definition of the baseline.

## Leaning

Option 1, once the audit side is confirmed to exist and to be read-only. A first run on one host shows how
many of its checks the allow-list already covers and how many are noise for a lab of this size.
