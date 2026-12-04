# Pre-bakes what molecule_helpers/playbooks/prepare_dind.yml otherwise
# installs fresh on every Molecule run: Docker Engine, the fuse-overlayfs
# storage driver, and python3-requests. Mirrors, but does not invoke,
# ansible/roles/docker/tasks/main.yaml — that role also enables+starts the
# systemd unit, which needs a running init system `docker build` doesn't
# have. Update both files together if the docker role's package list or
# apt-repo setup changes. A test keeps the key fingerprint below equal to the
# role's; the rest of the drift has no automated check yet.
#
# docker-ce's postinst enables the unit via debian's systemd triggers
# regardless of whether systemd is PID 1 at install time, so an explicit
# `systemctl enable` isn't needed here — verify with
# `systemctl is-enabled docker` after boot (see docs/molecule-dind-image.md).
#
# NOT used by ansible/roles/docker's own Molecule scenario, which tests
# that installation from a clean image — baking Docker in here would make
# that test tautological.
# hadolint ignore=DL3007 # test scaffolding, not a deployed app — see top-of-file comment.
FROM geerlingguy/docker-ubuntu2604-ansible:latest@sha256:93834d97d0597ac0f4e8a2c499f805f36c0df3c09305ae8d7a08197368e70c2c AS general

# hadolint ignore=DL3008 # mirrors ansible/roles/docker's own unpinned apt installs — see top-of-file comment.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        gpg \
        python3-debian \
        python3-requests \
        fuse-overlayfs \
    && install -m 0755 -d /etc/apt/keyrings \
    && curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /tmp/docker.asc \
    && gnupg_home=$(mktemp -d) \
    && gpg --batch --no-options --homedir "$gnupg_home" --show-keys --with-colons /tmp/docker.asc > "$gnupg_home/listing" \
    && test "$(awk -F: '$1 == "pub" { primary = 1; next } $1 == "fpr" && primary { print $10; primary = 0 } $1 ~ /^(sub|sec|ssb)$/ { primary = 0 }' "$gnupg_home/listing")" \
        = 9DC858229FC7DD38854AE2D88D81803C0EBFCD88 \
    && rm -rf "$gnupg_home" \
    && install -m 0644 /tmp/docker.asc /etc/apt/keyrings/docker.asc \
    && rm /tmp/docker.asc \
    && . /etc/os-release \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
        > /etc/apt/sources.list.d/docker.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        docker-ce \
        docker-ce-cli \
        containerd.io \
        docker-buildx-plugin \
        docker-compose-plugin \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Baked as the default so scenarios that don't manage their own
# daemon.json (everything except bind9) get it for free. bind9's own
# prepare.yml removes this file outright before setting the storage
# driver via a systemd drop-in instead — see that file's comment for
# why (its own role merges into daemon.json rather than overwriting
# it, which would otherwise preserve this key and collide with the
# CLI flag).
RUN mkdir -p /etc/docker \
    && printf '{\n  "storage-driver": "fuse-overlayfs"\n}\n' > /etc/docker/daemon.json

# The image for bind9's scenarios, published as the `bind9` tag: the general
# image plus what their prepare would install on every run, `dnsutils` for the
# verify's dig query and `systemd-resolved` for the stub listener the role's
# task turns off. Its configuration is left as the package installs it, with
# the stub listener on, so that task still has something to change. The apt
# index is stripped as in the general image.
FROM general AS bind9
# hadolint ignore=DL3008 # same unpinned installs the bind9 scenario's prepare made.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        dnsutils \
        systemd-resolved \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Last, so a build with no --target makes the general image.
FROM general
