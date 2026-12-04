#!/usr/bin/env bash
# Smoke test for docker/molecule-dind/Dockerfile: what it pre-bakes so
# Molecule scenarios skip installing it — Docker Engine, python3-requests,
# fuse-overlayfs, and the fuse-overlayfs daemon.json default — and the
# cryptography library the lldap helper's community.crypto tasks import.
# The image's own default command is systemd, so the entrypoint is overridden.
# The `bind9` variant carries what bind9's scenarios need on top, and the
# general image must not, since systemd-resolved changes every container
# that has it.
# Usage: molecule-dind.sh <image> [variant]
set -euo pipefail

variant=${2:-general}

docker run --rm --entrypoint sh "$1" -c '
  set -e
  docker --version
  dockerd --version
  python3 -c "import requests"
  python3 -c "import cryptography"
  command -v fuse-overlayfs
  grep -q fuse-overlayfs /etc/docker/daemon.json
'

case "$variant" in
  general)
    docker run --rm --entrypoint sh "$1" -c '
      if dpkg -s systemd-resolved > /dev/null 2>&1; then echo "systemd-resolved is installed" >&2; exit 1; fi
      if command -v dig > /dev/null; then echo "dig is installed" >&2; exit 1; fi
    '
    ;;
  bind9)
    # The stub listener stays on, so bind9's task that turns it off has something to change.
    docker run --rm --entrypoint sh "$1" -c '
      set -e
      dpkg -s systemd-resolved > /dev/null
      command -v dig
      if grep -rqs "^DNSStubListener=no" /etc/systemd/resolved.conf /etc/systemd/resolved.conf.d; then echo "the stub listener is off" >&2; exit 1; fi
    '
    ;;
  *)
    echo "unknown variant: $variant" >&2
    exit 1
    ;;
esac
