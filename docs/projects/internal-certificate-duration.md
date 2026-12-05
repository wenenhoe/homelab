---
id: PROJ-internal-certificate-duration
title: "Internal certificate duration"
type: project
status: building
blocked: false
summary: "Apply the step-ca claim duration on every start, move it from 720h to 240h, and reissue the internal certificates at it, then accept the decision."
decision: ADR-0008/1
allowed_paths:
  - docker/step-ca/scripts/entrypoint.sh
  - docker/step-ca/compose.yaml.j2
  - ansible/tests/test_step_ca_entrypoint.py
  - ansible/roles/step_ca_cert/defaults/main.yaml
  - docs/topics/services/step-ca.md
  - docs/topics/records/step-ca.md
  - docs/topics/monitoring/gatus.md
sweep_terms:
  - 720h
  - 720 hours
---

# Internal certificate duration

Puts [ADR 0008 revision 1 (Internal certificate lifetime)](../decisions/0008-internal-certificate-lifetime/revision-001.md)
into practice. It is staged because the CA applies its claim duration only when `config/ca.json` does not exist yet,
so changing the value alone would leave a running CA at 720h. Each stage is one pull request.

## Scope

- `docker/step-ca/scripts/entrypoint.sh`: the claim duration is applied on every start, not only at first init, and
  `ansible/tests/test_step_ca_entrypoint.py` covers it.
- `STEP_CA_DEFAULT_CERT_DURATION` in `docker/step-ca/compose.yaml.j2`, and the topic docs that quote 720h:
  [`step-ca.md`](../topics/services/step-ca.md), the step-ca service record, and the margin text in
  [`gatus.md`](../topics/monitoring/gatus.md).
- `step_ca_cert_heartbeat_margin` stays 72h; its comment in `ansible/roles/step_ca_cert/defaults/main.yaml` is
  corrected if it still reads as pending.

Not in: the `cert-renewer@` timer schedule, a different heartbeat design, and the one-time initialisation of the CA
([ADR 0007 (Internal CA initialization)](../decisions/0007-internal-ca-initialization-and-identity-persistence/revision-000.md)).

## Decision

[ADR 0008 revision 1 (Internal certificate lifetime)](../decisions/0008-internal-certificate-lifetime/revision-001.md),
`approved`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | Apply the duration on every start | Done | The entrypoint runs `provisioner update` with `STEP_CA_DEFAULT_CERT_DURATION` on each start, after the init that stays gated on `config/ca.json`, and stops before `exec step-ca` when the update fails; a unit test covers a fresh volume, an existing volume at the configured value and one whose value changed; the value is still 720h |
| 2 | Move the value to 240h | Not started | `compose.yaml.j2` and the entrypoint test carry 240h; the step-ca and Gatus topic docs and the service record state 240h and the margin it leaves; a CA restarted on an existing volume issues 240h certificates |

Stage status is `Not started`, `In progress`, or `Done`.

### Why this order

Stage 1 changes nothing that runs: it applies the value already in force. Stage 2 is then a one-line change to the
value that the maintainer can revert alone.

## Acceptance criteria

- [ ] `step ca certificate` against the running CA yields a certificate whose lifetime is 240h.
- [ ] `lldap` and `openbao` hold certificates reissued at 240h (their certificate volumes emptied so `step_ca_cert`
      issues again), and `cert-renewer@` renews them from the reissued
      certificate at about two thirds of its life.
- [ ] The Gatus heartbeat endpoints for both stay healthy through one renewal.
- [ ] No topic doc still states 720h for these certificates.

## Agent handoff

Keep this section: all work here is agent work, so no building project is exempt. Stop conditions are in
[`README.md#stop-conditions`](README.md#stop-conditions); they apply without being restated here.

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** the CA's keys and provisioner password handling, and the `cert-renewer@` timer.
- **Relevant files and interfaces:** `docker/step-ca/scripts/entrypoint.sh`, `step ca provisioner update --x509-default-dur`.
- **Required checks:** `ansible/tests/test_step_ca_entrypoint.py`, the `step_ca_cert` Molecule scenarios, and
  `pre-commit run --all-files`.

## Risks

- Renewal keeps a certificate's lifetime: a certificate issued at 30m under a 2h provisioner default renewed at 30m
  (`step-ca` 0.30.2, throwaway CA). The `lldap` and `openbao` certificates therefore stay at 720h until they are
  issued again, and `step_ca_cert` issues only when no certificate exists. The reissue is an operational run, covered
  by the second acceptance criterion, not a stage.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
