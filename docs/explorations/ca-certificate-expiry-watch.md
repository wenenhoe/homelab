---
id: EXP-ca-certificate-expiry-watch
title: "What watches the expiry of the internal CA's own certificates, and how are they replaced?"
type: exploration
status: open
summary: "Whether a check should read the CA's root and intermediate certificate dates and report through the heartbeat pattern, what margin it needs, and what replacing the root across every host involves."
topic: ingress-tls-pki
related: [ADR-0007, ADR-0008, ADR-0072]
---

# The question

The leaf certificates the CA issues last 240 hours and are watched twice: each
consumer's renewer pushes a daily liveness heartbeat and each host checks its
certificates once a day ([ADR 0008](../decisions/0008-internal-certificate-lifetime.md),
[ADR 0072](../decisions/0072-job-heartbeats.md)). The CA's own root and intermediate
certificates are not leaves, and the record leaves open whether anything watches
their expiry or how they are replaced
([`step-ca.md`](../topics/records/step-ca.md#observability)). A root that ends takes every
certificate it signed with it, on every host at once. What should watch the two
certificates, and what is the replacement for the root?

## What bears on it

- **Where they are.** The CA keeps its certificates under `certs/` in its `data`
  volume, and the root certificate is public. Each consumer caches the root through
  `step_ca_client`, and `tinyauth` trusts it for LDAPS through `tinyauth_ca_trust`
  ([`step-ca.md`](../topics/records/step-ca.md#dependencies)). The root's fingerprint is read
  from the host with `step certificate fingerprint`
  ([`step-ca.md`](../topics/services/step-ca.md)).
- **The pattern that exists.** A job pushes a daily heartbeat only while a certificate
  has more than a margin left, so the alert follows while the certificate is still
  valid ([ADR 0072](../decisions/0072-job-heartbeats.md)). The same shape could read a
  root or an intermediate. Its margin must exceed the time the replacement takes,
  which is not known until the replacement is written.
- **The replacement is the open part.** A new root has to reach the cached copy on
  every consumer, the trust `tinyauth` holds, and the pinned fingerprint, before the old
  one ends, and the leaves issued under the old one stay valid until they expire.
  What a rollover would be, whether an intermediate can be replaced alone, and
  how long both roots would need to coexist have not been worked out.
- **Dates stay out of the repository.** The two expiry dates are a clock on the
  lab, so the answer records the check and the procedure, never the dates. A
  reminder that names a date is not an option for that reason.
- **Not examined.** The lifetimes the CA's initialisation gives the root and the
  intermediate, which `step certificate inspect` reads from the files.

## Options

- **A daily check on the CA host with a margin.** It reads the root and the
  intermediate, pushes a heartbeat while both have more than the margin left, and
  joins the `certs` group in `heartbeat_jobs`. It reuses the pattern and the alert
  route. It costs one job on `security` and a margin that needs the replacement
  procedure to be settled first.
- **Extend the existing per-host expiry check to the cached root.** Each host already
  runs a daily certificate check, so the cached root file is one more path. It covers
  the root on every consumer but not the intermediate, which only the CA host holds.
- **Write the replacement first and the check after.** The procedure decides the
  margin, so a check with a guessed margin could alert too late to act. It delays the
  alert, and the root has a long way to go before that matters.

## Leaning

The first option, written with the replacement procedure so the margin is a number
the procedure gives. What would change it: the replacement turns out to be a
reissue of the whole CA, in which case the check is a reminder to start it and the
margin is long.
