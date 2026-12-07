# step-ca: Service Record

The private certificate authority for internal TLS, on `security`. Its initialisation, certificate lifetime and client flow are in [`step-ca.md`](../services/step-ca.md). The catalog's facts (host, volumes, backup) are in the [coverage table](https://wenenhoe.github.io/homelab/dr-coverage/).

## Dependencies

- Needs the `caddy-proxy` network, the `data` volume, and the `step-ca-password` and `step-ca-provisioner-password` secrets ([`step-ca.md`](../services/step-ca.md#secrets)). Those secrets are read from OpenBao at deploy time.
- Needs OpenBao for the deploy that renders its `.env`, and OpenBao needs it for its own certificate: the loop is broken by the `bootstrap-security.yaml` playbook ([`backup-restore.md`](../security/openbao/backup-restore.md#rebuilding-security)).
- Needed by `lldap` and `openbao` for their leaf certificates (`step_ca_cert`), and by `tinyauth` for the root it trusts to verify LDAPS (`tinyauth_ca_trust`).
- Issuance and renewal also need, on the consumer's own host, the root certificate cached by `step_ca_client`, `telegram_notify` for the failure alert, and `gatus_push` with one token and push URL per job. The `cert-renewer@` and `cert-renewer-heartbeat@` units run `smallstep/step-cli` containers on `caddy-proxy` there, so a consumer moved to another host needs those and a route to `step-ca:9000`. The step-cli image is pinned apart from step-ca's own; Renovate bumps the two in one group (`.github/renovate.json5`), so their versions need not match.

## Data

- The CA's private keys, its password and its provisioner configuration, in the `data` volume.
- The root certificate is public. The two passwords are secrets.

## Exposure

- Reachable on `caddy-proxy` only, by container name on port 9000. It has no Caddy route and no published port ([`step-ca.md`](../services/step-ca.md#network)).
- Consumers authenticate with the provisioner password for first issuance and with their own certificate (mTLS) for renewal ([`lldap.md`](../services/lldap.md)).
- It makes no outbound calls that this record can name. Unknown: check the container's network traffic if that matters.
- It keeps one capability, `NET_BIND_SERVICE`, because the binary requires it ([`adding-an-app.md`](../deploy/adding-an-app.md#container-hardening)).

## Threat model

- Whoever holds the CA key or the provisioner password can mint a certificate any internal service would trust. Both passwords are generated and held in OpenBao, and the CA is reachable only from containers on `caddy-proxy`. On `security` those are Caddy, `tinyauth`, `lldap`, `openbao`, `beszel-hub` and `gatus`, besides the consumers' step-cli containers, so each of them can reach port 9000. Issuance then rests on the provisioner password, and renewal on holding a current certificate.
- A leaked leaf certificate lets its holder impersonate that one service until it expires; certificates last 240 hours ([ADR 0008](../../decisions/0008-internal-certificate-lifetime/revision-001.md)).
- Any container added to `caddy-proxy` on `security` can reach the CA the same way, so the provisioner password's strength and where it is stored carry the threat model.

## Observability

- The image's health check runs `step ca health` from inside the container, and Beszel reports the container's state ([`beszel.md`](../monitoring/beszel.md)).
- A CA that is up but not renewing shows as a missed `cert-renewer-*` heartbeat in Gatus ([`gatus.md`](../monitoring/gatus.md)). The `cert-expiry-*` heartbeats are Caddy's check of the certificate it serves, not of this CA ([`caddy.md`](../services/caddy.md#cert-expiry-alerting)).
- Nothing watches the expiry of the CA's own root and intermediate certificates. When the intermediate lapses, every renewal fails at once and the first sign is a missed `cert-renewer-*` heartbeat. Read their dates with `step certificate inspect` on the files under `certs/` in the `data` volume. Unknown: how the root and intermediate are replaced, which also means distributing a new root to every host through `step_ca_client` and `tinyauth_ca_trust`.

## Disaster recovery

Recovery tier 1. The `data` volume is backed up on the generic schedule ([`backup.md`](../disaster-recovery/backup.md)). A rebuild of `security` needs the CA archive fetched and decrypted by hand before any secret is reachable ([`rebuild-runbook.md`](../disaster-recovery/rebuild-runbook.md#still-done-by-hand)). Acceptable loss: one day, the interval between nightly archives. The keys and configuration rarely change, so what a restore can lose is the issuance records since the last archive, and the certificates they describe stay valid. Acceptable downtime: 72 hours. Certificates last 240 hours and the renewer runs every 15 minutes, so a consumer keeps running while the CA is down; only renewal and new issuance wait, and the heartbeat alerts once a certificate is within 72 hours of expiring.

## Lifecycle

- Upgrade: bump the pinned image in the compose template and deploy. The initialisation runs only when `config/ca.json` is absent, so an upgrade does not reinitialise ([`step-ca.md`](../services/step-ca.md#custom-entrypoint-not-docker_stepca_init_)).
- A certificate that has already expired cannot renew itself, since renewal authenticates with the certificate. Reissue it as in [`step-ca.md`](../services/step-ca.md#changing-a-certs-names): remove its `fullchain.pem` from the consumer's `certs` volume and run the deploy again.
- Removal: Unknown. Removing the CA invalidates every certificate it issued; check the consumers listed above first.
- Waits on nothing at start. Everything else that uses TLS waits on it.
