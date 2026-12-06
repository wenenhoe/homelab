# Caddy: Reverse Proxy & TLS

The `caddy` role runs on **every** host in the inventory, giving each host its own reverse proxy fronting only the apps it locally runs. See [ADR 0002 (Reverse-proxy config from repo)](../../decisions/0002-reverse-proxy-configuration-reproducible-from-repo/revision-000.md) for why Caddy over a UI-configured proxy like Nginx Proxy Manager.

## Custom image

Caddy's DNS-01 challenge support for DigitalOcean isn't in the stock image, so `docker/caddy/Dockerfile` uses `xcaddy` to build Caddy with the `github.com/caddy-dns/digitalocean` plugin. A GitHub Actions workflow (`.github/workflows/build-caddy-image.yml`) builds and pushes it to `ghcr.io/wenenhoe/caddy-digitalocean`, tagged by Caddy version. Hosts pull it like any other app's image — the `caddy` role has no build step. See [`ci/gates.md`](../engineering/ci/gates.md#dockerfile-changes) for the workflow's triggers.

The plugin is pinned by pseudo-version in the `xcaddy` command, since it has no release tags, and a Renovate manager moves it. A new version waits three days like an image tag ([release age](../engineering/ci/renovate.md#release-age)).

## Caddyfile generation

`Caddyfile.j2` is rendered from the host's `resolved_apps` and covers three concerns:

1. A global `cert_issuer acme` block using the DigitalOcean DNS provider
   and public DNS resolvers, so certs come via DNS-01 (no port 80/443
   exposure to a CA required). The resolvers are `caddy_dns_resolvers` in
   `group_vars/all/main.yaml`, which the gateway play reads too: the gateway denies
   direct DNS from the app hosts to anything else
   ([`opnsense-gateway.md`](../infra/tofu/opnsense-gateway.md#what-it-writes)), so a
   resolver is changed in that one variable.
2. A reusable `tinyauth_forwarder` snippet — `forward_auth` to Tinyauth's
   `/api/auth/caddy`, forwarding host/proto/URI and copying back the
   `Remote-*` identity headers. If the host runs Tinyauth itself, its own
   wildcard vhost, `*.{{ lan_domain }}`, renders first, outside the
   `caddy_domain` one since it *is* the auth provider and lives one domain
   level up. It has one `handle` for `tinyauth_host` and answers `403 Access
   Denied` to any other name under `lan_domain`.
3. A wildcard vhost, `*.{{ caddy_domain }}`, with one `handle`
   block per routable app (see
   [ADR 0003 (Proxied-app certificates)](../../decisions/0003-certificate-issuance-for-proxied-apps/revision-001.md) for
   why wildcard-by-default, with no exact-name certificate for any host name). Each
   matches `host {{ route.host
   }}.{{ caddy_domain }}`, optionally imports `tinyauth_forwarder`
   (`auth` defaults to `true`; some apps like Cobalt opt out), then
   reverse-proxies to `upstream`. Unmatched requests get `403 Access
   Denied`.

Tinyauth's session cookie, `tinyauth-session-<identifier>`, is scoped to the
parent domain, so the browser sends it to every app host. The
`strip_tinyauth_cookie` snippet, imported by each app's `reverse_proxy`, removes
it from the request before the upstream sees it. That covers routes with
`auth: false` too. The `forward_auth` request is built separately from the
proxied one, so Tinyauth still receives the cookie it needs, and Tinyauth's own
domain block does not import the snippet. A request whose only cookie is the
session cookie reaches the upstream with an empty `Cookie` header.

## Deploy ordering

Config generation and deploy/restart happen in Play 2, before any
backend app exists. Every run renders the Caddyfile to `Caddyfile.staged` in
Caddy's stack directory and, once that has passed validation, copies it to
`Caddyfile` there, which the container mounts read-only. The deploy recreates
Caddy when that file changed (Compose can't detect it on its own), so a
Caddyfile-only change recreates Caddy in the same run, and a run that stopped
after the copy, before Caddy was recreated, is finished by the next. See
[`volumes.md`](../deploy/volumes.md#files-mounted-read-only-from-the-stack-directory).

Before the file is served, every run validates the staged Caddyfile with `caddy validate` in a throwaway container of the image the compose file runs, with no network. A config Caddy rejects, such as two site blocks for one host, fails the play while the previous Caddyfile is still the one being served, and it is not served on a later run either: the validation runs again before the copy each time.

## Runtime config

`docker/caddy/compose.yaml`: exposes `80/tcp`, `443/tcp`, `443/udp`
(HTTP/3), joins the `caddy-proxy` network, mounts `Caddyfile` from the stack
directory read-only plus the `data` and `config` volumes for certs and
admin-API state.

## Checking the served certificate

```sh
# paste alone; it waits for a routed hostname
read -r -p 'hostname: ' name
```

```sh
openssl s_client -connect "$name:443" -servername "$name" </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -enddate
```

## Cert-expiry alerting

`caddy_cert_expiry` (a separate role, runs right after this one in Play
2) alerts if the live-serving cert on this host is expiring soon or
unreachable — see [`telegram-notifications.md`](../monitoring/telegram-notifications.md).
