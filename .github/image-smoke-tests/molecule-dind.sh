#!/usr/bin/env bash
# Smoke test for docker/molecule-dind/Dockerfile, which makes three images.
# Every one is a systemd container the controller's Ansible runs modules in over
# `docker exec`, so none carries Ansible or a compiler, and each has python3
# with the apt module's library. The image's own default command is systemd, so
# the entrypoint is overridden.
#  - base: nothing else. The scenarios that test a role's own install run on
#    it, so it must not carry Docker.
#  - general: what Molecule scenarios skip installing — Docker Engine,
#    python3-requests, fuse-overlayfs, and the fuse-overlayfs daemon.json
#    default — and the libraries the shared fixtures' community.crypto tasks
#    import. It must not carry systemd-resolved, which changes every container
#    that has it.
#  - bind9: general plus what bind9's scenarios need, with the stub listener on.
# Usage: molecule-dind.sh <image> [variant]    (variant: general, base or bind9)
set -euo pipefail

variant=${2:-general}

docker run --rm --entrypoint sh "$1" -c '
  set -e
  python3 -c "import apt, yaml"
  command -v systemctl > /dev/null
  command -v sudo > /dev/null
  for tool in ansible ansible-playbook gcc; do
    if command -v "$tool" > /dev/null; then echo "$tool is installed" >&2; exit 1; fi
  done
'

case "$variant" in
  base)
    docker run --rm --entrypoint sh "$1" -c '
      for tool in docker dockerd; do
        if command -v "$tool" > /dev/null; then echo "$tool is installed" >&2; exit 1; fi
      done
    '
    ;;
  general | bind9)
    docker run --rm --entrypoint sh "$1" -c '
      set -e
      docker --version
      dockerd --version
      python3 -c "import requests"
      python3 -c "import cryptography"
      command -v fuse-overlayfs
      grep -q fuse-overlayfs /etc/docker/daemon.json
    '
    if [ "$variant" = general ]; then
      docker run --rm --entrypoint sh "$1" -c '
        if dpkg -s systemd-resolved > /dev/null 2>&1; then echo "systemd-resolved is installed" >&2; exit 1; fi
        if command -v dig > /dev/null; then echo "dig is installed" >&2; exit 1; fi
      '
    else
      # The stub listener stays on, so bind9's task that turns it off has something to change.
      docker run --rm --entrypoint sh "$1" -c '
        set -e
        dpkg -s systemd-resolved > /dev/null
        command -v dig
        if grep -rqs "^DNSStubListener=no" /etc/systemd/resolved.conf /etc/systemd/resolved.conf.d; then echo "the stub listener is off" >&2; exit 1; fi
      '
    fi
    ;;
  *)
    echo "unknown variant: $variant" >&2
    exit 1
    ;;
esac
