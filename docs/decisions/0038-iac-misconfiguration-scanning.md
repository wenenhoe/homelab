---
id: ADR-0038
revision: 0
type: adr
title: IaC misconfiguration scanning
short: IaC misconfiguration scanning
solution: Trivy for Ansible; no scanner for OpenTofu, which `tofu validate` and its tests cover
summary: Which scanner checks Ansible and OpenTofu for misconfiguration, and whether Checkov replaces Trivy.
topic: security-hardening
status: accepted
---

# 0038. IaC misconfiguration scanning

## Context

[`security-scanning.md`](../topics/security/policy/security-scanning.md) documents Trivy's
existing Ansible misconfiguration scanner (`_trivy-scan.yml`), scoped
via `detect-changes` on PRs and unscoped weekly. Making it work at all
against this repo's layout took real, non-obvious engineering — a
`DEFAULT_ROLES_PATH` env var (Trivy's ansible scanner never reads
`ansible.cfg`'s `roles_path`), and a hand-generated `ansible.playbooks`
list (Trivy's own playbook auto-discovery is non-recursive and never
finds anything under `playbooks/`) — both confirmed against Trivy's
source and documented inline in `_trivy-scan.yml`.

The OpenTofu root module now exists in `tofu/`
([`vm-provisioning.md`](../topics/infra/vm-provisioning.md#tofu-project)),
and no misconfiguration scanner covers it. Checkov supports both Ansible and Terraform/OpenTofu as
first-class frameworks in one tool, raising two questions: whether a
scanner is worth adding for `tofu/`, and whether to consolidate Ansible
onto Checkov rather than run two scanners.

A one-off comparison was run against this repo's real `ansible/` tree
(13 playbooks, 26 roles) to ground that second question in this repo's
findings rather than the tools' general reputations:

- Trivy's ansible-specific checks are not embedded in its binary —
  they're fetched at scan time from an OCI registry
  (`mirror.gcr.io/aquasec/trivy-checks`). With that host unreachable,
  Trivy fell back to embedded-only checks and reported zero
  misconfigurations across a correctly-parsed 331-task role graph —
  not an error, a silent "clean" result. This repo's CI does not hit
  that case: a recent `ansible-misconfig-scan` run logged `[checks-client]
  Using existing checks from cache` with the path
  `.cache/trivy/policy/content` and no "Falling back to embedded checks"
  line. The embedded set has no Ansible checks, so a cache directory of
  downloaded checks exists only after a download succeeded.
  The job restores that cache by date with an older-key fallback, so on a
  day the registry is unreachable the scan can still run on the bundle
  from an earlier day. A "Falling back to embedded checks" line in an
  `ansible-misconfig-scan` log means that day's scan covered nothing.
- Checkov ran fully self-contained, no runtime network dependency,
  ~6s cold on this repo's `ansible/` tree. It surfaced 23 findings
  across only two check IDs: `CKV2_ANSIBLE_1` ("HTTPS url used with
  uri") and `CKV2_ANSIBLE_3` ("block handles task errors").
- At least one `CKV2_ANSIBLE_1` finding is a confirmed false positive:
  `secrets/tasks/vault_login.yaml`'s `secrets_vault_base_url` is a
  hardcoded `https://` scheme with a Jinja-templated hostname
  (`"https://openbao.{{ hostvars[...].caddy_domain }}:{{ ... }}"`) —
  Checkov can't resolve the template and flags it anyway.
- By default, Checkov scans every YAML file under `ansible/` as
  candidate Ansible content, including `roles/*/molecule/*/converge.yml`
  and `verify.yml` test fixtures — roughly 14 of the 23 findings are
  `CKV2_ANSIBLE_3` hits inside those fixtures. Trivy's current scope is
  narrower by design (the 13 real playbooks plus their resolved role
  graph only), matching this repo's existing "test scaffolding isn't
  production automation" line drawn elsewhere (`ansible/tests/` is
  covered by `pytest`, not `ansible-lint`'s repo-wide sweep, for the
  same reason).

A spike with Checkov 3.4.14 against the current tree found:

- `tofu/` declares only `bpg/proxmox` resources and `terraform_data`.
  Checkov's Terraform framework ships no checks for either (its
  resource checks cover cloud and SaaS providers such as AWS, Azure,
  GCP and Kubernetes, not Proxmox), so a scan of `tofu/` reports no
  passed or failed check at all.
- `CKV2_ANSIBLE_1` flagged 17 tasks and `CKV2_ANSIBLE_3` 26, 43 in all.
  `--skip-check CKV2_ANSIBLE_1` removes the first set, and
  `--skip-path 'ansible/roles/.*/molecule/.*'` removes the Molecule
  fixtures but leaves one hit in
  `roles/molecule_helpers/tasks/start_openbao_test_target.yaml`, which
  lives outside a `molecule/` directory. Both controls work as stock
  config; the `vault_login.yaml` false positive did not reproduce
  against 3.4.14.

## Decision

Keep Trivy for Ansible misconfiguration scanning as-is, and add no
scanner for `tofu/`.

Checkov has no checks for the `bpg/proxmox` or `terraform_data`
resources that `tofu/` declares, so adopting it there would add a tool
that reports nothing. `tofu validate` in `pr-checks.yml` and the
`.tftest.hcl` suites remain the checks on that code. With no Tofu
trigger, the Ansible migration to Checkov has no reason either: it would
trade a working scan for one that needs `--skip-check` and `--skip-path`
tuning, for no new coverage.

Trivy's secret-scan job is unaffected; this decision is scoped to
misconfiguration scanning.

## Consequences

- No CI change from this decision; `_trivy-scan.yml` and
  `security-scanning.md` stay as-is.
- Reopen it when `tofu/` declares resources of a provider Checkov has
  checks for, or when Trivy's Ansible checks stop being downloadable
  reliably. Re-run the comparison then rather than trust these numbers,
  since tool versions and rule sets will have moved on.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | 2026-09-21 | The first solution. | |
