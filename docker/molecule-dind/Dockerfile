# Three images from one file, published as tags of ghcr.io/wenenhoe/molecule-dind.
#
# base: a systemd container for Molecule to run a role against, with python3 for
# the modules the controller's Ansible runs in it over `docker exec` and nothing
# else: no Ansible (nothing runs one in an instance, the controller's does
# every playbook), no compiler and no Docker. The scenarios that test a role's
# own install (docker, apt, cd_agent, host_hardening, qemu_guest_agent,
# tailscale_node) run on it, since anything baked into it would make that test
# tautological. Its setup follows geerlingguy/docker-ubuntu2604-ansible, which
# it replaces: systemd as the command, no udev or getty units, the initctl
# stand-in that `service` needs, and a UTF-8 locale.
#
# general: base plus what molecule_helpers/playbooks/prepare_dind.yml otherwise
# installs fresh on every Molecule run (Docker Engine, the fuse-overlayfs
# storage driver, python3-requests) and the libraries the shared fixtures'
# community.crypto and community.docker tasks import on the instance. Mirrors,
# but does not invoke, ansible/roles/docker/tasks/main.yaml: that role also
# enables+starts the systemd unit, which needs a running init system
# `docker build` doesn't have. Update both files together if the docker role's
# package list or apt-repo setup changes. A test keeps the key fingerprint
# below equal to the role's; the rest of the drift has no automated check yet.
#
# docker-ce's postinst enables the unit via debian's systemd triggers
# regardless of whether systemd is PID 1 at install time, so an explicit
# `systemctl enable` isn't needed here — verify with
# `systemctl is-enabled docker` after boot (see docs/molecule-dind-image.md).
#
# bind9: general plus the two packages bind9's scenarios need.
FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd AS base

ARG DEBIAN_FRONTEND=noninteractive

# hadolint ignore=DL3008 # test scaffolding: unpinned like the installs in the stages below.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        apt-utils \
        ca-certificates \
        iproute2 \
        locales \
        python3 \
        python3-apt \
        python3-yaml \
        rsyslog \
        sudo \
        systemd \
        systemd-cron \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc /usr/share/man

# hadolint ignore=SC2016 # $ModLoad is rsyslog's directive, not a shell variable.
RUN sed -i 's/^\($ModLoad imklog\)/#\1/' /etc/rsyslog.conf \
    && locale-gen en_US.UTF-8

COPY initctl_faker /initctl_faker
RUN chmod +x /initctl_faker \
    && rm -f /sbin/initctl \
    && ln -s /initctl_faker /sbin/initctl \
    && rm -f /lib/systemd/system/systemd*udev* /lib/systemd/system/getty.target

VOLUME [/sys/fs/cgroup /tmp /run]
CMD ["/lib/systemd/systemd"]

FROM base AS general

# hadolint ignore=DL3008 # mirrors ansible/roles/docker's own unpinned apt installs — see top-of-file comment.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        gpg \
        python3-debian \
        python3-requests \
        python3-cryptography \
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
