FROM busybox:1.38.0-musl@sha256:d08c8fa1bd2ff48a2e28bab531d5076edf66eed42730a526557206210ebe529c AS data-dir
RUN mkdir -p /data

FROM twinproduction/gatus:v5.38.0@sha256:085ed63da963728965d00a3c78aa6167e3bf135218485b893201758e079e8415

# twinproduction/gatus is FROM scratch, like quxfoo/wastebin: a static
# wget for a healthcheck to exec, and an owned /data for a fresh named
# volume to inherit. docker/wastebin/Dockerfile explains both.
COPY --chmod=755 --from=busybox:1.38.0-musl@sha256:d08c8fa1bd2ff48a2e28bab531d5076edf66eed42730a526557206210ebe529c /bin/wget /wget
COPY --chown=10001:10001 --from=data-dir /data /data
VOLUME /data

# Upstream sets no USER, so without this the container runs as root.
USER 10001:10001
