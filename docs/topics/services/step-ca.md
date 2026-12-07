# step-ca: Internal PKI

`step-ca` is a private X.509 certificate authority for internal,
service-to-service TLS — signing certs for the lab's own `.{{ lan_domain
}}`-style names, not proving control to a public CA. `step_ca_cert` and
`tinyauth_ca_trust` (see [`lldap.md`](lldap.md) and
[`deployment.md`](../security/openbao/deployment.md)) are its real consumers: lldap's LDAPS cert
and OpenBao's TLS listener cert both come from here via `step_ca_cert`
(one role, two per-app instances — see `ansible/roles/step_ca_cert`),
and tinyauth trusts the root via `tinyauth_ca_trust`.

## Custom entrypoint, not `DOCKER_STEPCA_INIT_*`

`scripts/entrypoint.sh` runs `step ca init` by hand instead of using
the official image's `DOCKER_STEPCA_INIT_*` auto-init, followed by one
`step ca provisioner update --x509-default-dur` call to set the claim
duration explicitly. The init runs once, gated on the same
`config/ca.json`-doesn't-exist check the stock entrypoint uses, so a
restart with an already-initialized `data` volume keeps its identity. The
duration update runs on every start, so a changed
`STEP_CA_DEFAULT_CERT_DURATION` reaches a CA whose config already exists;
a failed update stops the script before `exec step-ca`. See
[ADR 0007 (Internal CA initialization)](../../decisions/0007-internal-ca-initialization-and-identity-persistence/revision-000.md)
for why: the stock auto-init can't keep the CA's own password and the
provisioner's password independent, and has no flag for claim
durations.

The script is mounted read-only from the stack directory, not seeded into a volume, and a change to it recreates the container in the same deploy ([`volumes.md`](../deploy/volumes.md#files-mounted-read-only-from-the-stack-directory)).

The claim duration itself is set to 240h, not step-ca's own 24h
default — see
[ADR 0008 (Internal certificate lifetime)](../../decisions/0008-internal-certificate-lifetime/revision-001.md).
The heartbeat margin bounds how short it can go
([`gatus.md`](../monitoring/gatus.md#the-cert-renewer-liveness-push)). A renewal
keeps the lifetime of the certificate it renews, so a certificate issued under an
earlier duration keeps it until it is issued again.

## DNS names and the health check

`STEP_CA_DNS_NAMES` (`configs/env.j2`) lists `step-ca` before
`step-ca.{{ caddy_domain }}`, and the order of the *first* name matters:
`step ca init` writes it into `defaults.json`'s `ca-url`, and the
upstream image's own `HEALTHCHECK` runs `step ca health` against
exactly that URL, from inside the container. `step-ca` — this compose
service's own name, which Docker's embedded DNS resolves back to the
container itself on `caddy-proxy` — has to stay first, or the health
check tries to reach a name the container can't resolve to itself and
reports unhealthy even though the CA is running fine. This is a
well-documented footgun upstream; several people have hit exactly this
running step-ca behind a reverse proxy or on Docker Swarm.

To read it on `security`:

```sh
docker inspect -f '{{.State.Health.Status}}' step-ca
```

## Network

Reachable only on `caddy-proxy`, by container name (`step-ca:9000`) —
no Caddy vhost (no `routes:` key in its `app_catalog` entry, the same
pattern `bind9` uses), and no host port published. A CA's admin/signing
API isn't something to put behind a reverse proxy the way an ordinary
web app is.

No host-level access needed: every consumer of this CA, including
`step_ca_cert`'s own systemd renewal unit and one-time issuance task
(see [`lldap.md`](lldap.md) and [`deployment.md`](../security/openbao/deployment.md)), runs `step`
via the official `smallstep/step-cli`
image rather than a host-installed binary — a container on `caddy-proxy`
that reaches this one by its real container name, the same way any
other consumer would. Nothing in this repo ever needed a host process
to resolve "step-ca" by name, so there's no loopback port publish or
extra SAN to carry for that purpose.

## Requesting a certificate: manual test client

From any container joined to `caddy-proxy` with the `step` CLI
available:

```sh
docker run --rm -it --network caddy-proxy smallstep/step-cli sh
```

The CA root's fingerprint, on the host running step-ca (also in
`docker compose logs step-ca` from its first start):

```sh
docker exec step-ca step certificate fingerprint /home/step/certs/root_ca.crt
```

Inside the test shell:

```sh
# paste alone; it waits for that fingerprint, then your lan_domain
read -r -p 'fingerprint: ' fingerprint; read -r -p 'lan_domain: ' lan_domain
```

```sh
# Trust this CA's root
step ca bootstrap --ca-url https://step-ca:9000 --fingerprint "$fingerprint"
```

```sh
# Issue a cert — prompts for STEP_CA_PROVISIONER_PASSWORD (auto-generated,
# Vault-backed at secret/data/hosts/all/step-ca/step-ca-provisioner-password
# — docs/topics/security/openbao/auth.md shows the shell.py kv get pattern for
# reading a value like this back out).
step ca certificate "test-client.$lan_domain" test.crt test.key \
  --provisioner internal-services
```

`step_ca_cert`'s own initial-issuance task
(`ansible/roles/step_ca_cert/tasks/issue.yaml`) is the real, live version
of this — a single `step ca certificate` call with `--san`/`--password-file`/
`--ca-url`/`--root` set explicitly, not the interactive
`step ca bootstrap` flow above. That's the reference for a future
consumer to follow — this repo's "one explanation, one home" convention
expects that consumer's own docs to point back here, rather than
re-explaining provisioner auth or claim duration locally.

## Changing a cert's names

`step_ca_cert` requests two names per app: the common name and
`<common name>.<caddy_domain>`. It only issues when the app's `certs`
volume has no `fullchain.pem`, so changing either value (or
`caddy_domain`) doesn't reach a cert that already exists. On every run
with an existing cert, the role reads that cert's names with
`step certificate inspect` (in a read-only `smallstep/step-cli`
container, like the renewal unit's `needs-renewal` check) and **fails
loudly if they differ from the requested ones**, printing both sets. It
never reissues by itself, since a reissue restarts the app (and leaves
OpenBao sealed, see [`deployment.md`](../security/openbao/deployment.md)).

To reissue on purpose, remove the cert file and re-run the deploy; the
failure message prints this command filled in for the app and host:

```sh
# paste alone; it waits for the app and its host
read -r -p 'app: ' app; read -r -p 'host: ' host
```

```sh
# from ansible/
ansible-playbook playbooks/volume-file-rm.yaml --limit "$host,localhost" \
  -e volume_rm_app="$app" -e volume_rm_volume=certs \
  -e '{"volume_rm_paths": ["fullchain.pem"]}' \
  -e volume_rm_confirm=true -e volume_rm_stop_app=false
```

See [`volume-maintenance.md`](../deploy/volume-maintenance.md) for that playbook.
The names compared are the cert's DNS and IP SANs, as reported by
`step`'s `names` field.

## Secrets

`step-ca-password` and `step-ca-provisioner-password`
(`secret_catalog.yaml`, both `hex`/32) are Ansible-generated and
cached like any other secret — see [`secrets.md`](../security/secrets.md). Neither
is externally issued, so neither needs `source: manual`.
Neither is rotated with `rotate-secret.yaml`: they encrypt the CA's keys at
`step ca init` and a changed value locks step-ca out of them, as
[`secrets-rotation.md`](../security/secrets-rotation.md) explains.
