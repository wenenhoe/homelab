---
id: ADR-0008
revision: 1
type: adr
title: Internal certificate lifetime
short: Internal certificate lifetime
solution: A 240h default claim duration, within what the renewal heartbeat's margin tolerates
summary: How long certificates from the internal CA live, given the renewal automation that now exists.
topic: ingress-tls-pki
status: accepted
---

# 0008. Internal certificate lifetime

## Context

Revision 0 set step-ca's default
provisioner claim duration to 720h instead of step-ca's own 24h
default, because at the time nothing in this repo renewed certs
automatically — a 24h cert would have expired unattended. That automation
now exists: `step_ca_cert`'s `cert-renewer@` systemd timer, one instance each
for `lldap` and `openbao`.

The duration is set once, provisioner-wide
(`step ca provisioner update --x509-default-dur`, per
[ADR 0007 (Internal CA initialization)](0007-internal-ca-initialization.md)),
so it applies identically to both of step-ca's real consumers — there's
no per-service override to reason about separately.

The renewal timer itself
(`ansible/roles/step_ca_cert/templates/cert-renewer@.timer.j2`) runs
every 15 minutes (`OnCalendar=*:1/15`), with a 5-minute randomized
jitter — a check interval two to three orders of magnitude finer than
even step-ca's own 24h default duration. `step ca renew`'s own client
renews well before actual expiry (within a fraction of the cert's
remaining life, not at the last possible moment), so this timer
granularity gives enormous margin for a much shorter duration than
720h — the original 720h value was sized for a world with no automated
renewal at all, not tuned against the automation that now exists.

The renewal timer is not the only consumer of the duration. The daily
`cert-renewer-heartbeat@` push (`docs/topics/monitoring/gatus.md`) sends only
while a certificate is not within `step_ca_cert_heartbeat_margin` of expiry
(72h). That margin must exceed two daily intervals (48h) so one late push is
not an alert, and stay under the third of its life a healthy certificate
always has left, because renewal starts at two thirds. At 24h that third is
8h, so no margin satisfies both: a 24h certificate leaves the heartbeat
unable to push, and the endpoint alerts forever. The shortest duration the
existing heartbeat tolerates is therefore above 144h (three times 48h).

Renewal itself does not depend on the duration. `needs-renewal` fires at
two thirds of a certificate's life whatever that life is, and the Molecule
scenarios assert it with a 1-minute certificate
(`ansible/roles/step_ca_cert/molecule/renewal_timing/`). `default/` asserts
that `lldap` renews and restarts onto the new certificate, and `signal_chown/`
asserts that `openbao` renews, is handed back to its user and serves the
renewed certificate over the wire after SIGHUP. At 240h renewal starts at
160h and leaves 80h of 15-minute retries before expiry.

## Decision

Set the default provisioner's claim duration to 240h, down from 720h, which
shrinks the revocation-risk window ADR 0008's Consequences already names as
the reason to do this. 240h keeps `step_ca_cert_heartbeat_margin` at 72h
inside its limits (above 48h, below the 80h a healthy certificate always has
left). Land the value via the same `x509-default-dur` mechanism ADR 0007
established, with no change to `cert-renewer@`'s timer schedule. Step-ca's own
24h is reachable only with a different heartbeat design, which is out of
scope here.

## Consequences

- The value is `STEP_CA_DEFAULT_CERT_DURATION` in `docker/step-ca/compose.yaml.j2`
  and `ansible/tests/test_step_ca_entrypoint.py`. `step_ca_cert_heartbeat_margin`
  stays 72h, and the topic docs that quote 720h
  (`docs/topics/services/step-ca.md`, `docs/topics/records/step-ca.md`,
  `docs/topics/monitoring/gatus.md`) are updated in the same change. This is
  a parameter change, not new infrastructure.
- A renewal outage longer than 80h now expires certificates, where 720h
  tolerated 480h. The failure alert on `cert-renewer@` and the daily
  heartbeat exist to catch it well before that.
- A renewal keeps the lifetime of the certificate it renews, so a certificate
  issued under an earlier default keeps it until `step_ca_cert` issues again.
  The `lldap` and `openbao` certificates were reissued at 240h and a forced
  renewal kept it.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 1 | 2026-09-21 | Shortens the default claim duration from 720h to 240h. | Automatic renewal now exists, so the long duration that stood in for it is unneeded, and 240h is the shortest the renewal heartbeat's margin tolerates. |
| 0 | 2026-09-21 | The first solution. | |
