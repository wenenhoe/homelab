FROM caddy:2.11.9-builder@sha256:cda07fe9d82728c7ac44d844306d435e98131423dc7b114f05a8a8ecfff94707 AS builder
# The module has no release tags, so it is pinned by pseudo-version; without one the build takes whatever its default branch holds that day.
RUN xcaddy build --with github.com/caddy-dns/digitalocean@v0.0.0-20250606074528-04bde2867106

FROM caddy:2.11.9@sha256:ba5419d52b77fc3e52d78418342ed27f009d9d36dbae790d12a5dfbbde1b4ab7
# hadolint ignore=DL3018 # curl is for compose.yaml's healthcheck exec; alpine package versions aren't Renovate-tracked here.
RUN apk add --no-cache curl
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
