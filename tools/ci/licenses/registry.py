"""The registry of licences: one entry for each pin the repository holds.

An entry names the SPDX expression the pin's publisher states and where it was read
(docs/decisions/0090-licences-of-adopted-software/revision-000.md):

- A file source is the licence file on the default branch of the upstream
  repository the pin comes from, and the text in it must be the licence the entry
  names. A dual-licensed project names each of its files.
- A package source is the index's metadata for the locked version. It states the
  licence as free text or a classifier at times, so the entry records what the
  metadata says (`published`) and the SPDX expression it stands for (`spdx`), and the
  check compares what is published.
- An exception is software the rule does not cover, with its reason. The
  decision names two, and a change to them is a revision of that record.

A new pin needs an entry here, which a test asserts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from ci.licenses import osi

RAW = "https://raw.githubusercontent.com"
# The metadata of one locked version, which names its licence as the publisher gave it.
PYPI = "https://pypi.org/pypi/{name}/{version}/json"


class Kind(Enum):
    IMAGE = "image"
    BINARY = "binary"
    PYTHON = "python"
    PROVIDER = "provider"
    HOOK = "hook"
    COLLECTION = "collection"
    ACTION = "action"
    EXCEPTION = "exception"


# The two pieces of software ADR 0090 names as exceptions, and no others.
EXCEPTION_NAMES = ("minecraft-server", "windows-guest-os")

_RAW_URL = re.compile(rf"{re.escape(RAW)}/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/HEAD/[A-Za-z0-9_./-]+")


@dataclass(frozen=True, kw_only=True)
class Entry:
    kind: Kind
    # The pin as its tree names it (`pins.py` says how each kind is written).
    name: str
    # The SPDX expression the source states. An exception's is a `LicenseRef-` identifier.
    spdx: str
    sources: tuple[str, ...] = ()
    # A package's licence as its metadata words it, which `spdx` stands for. Only a package has one.
    published: str | None = None
    # Why the software is an exception. Only an exception has one.
    reason: str | None = None

    @property
    def key(self) -> tuple[Kind, str]:
        return self.kind, self.name

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.spdx.strip():
            raise ValueError(f"{self.kind.value} {self.name!r}: name the pin and its licence")
        if self.kind is Kind.EXCEPTION:
            self._check_exception()
            return
        if self.reason is not None:
            raise ValueError(f"{self.name}: only an exception has a reason")
        if self.kind is Kind.PYTHON:
            if self.sources != (PYPI,) or not (self.published or "").strip():
                raise ValueError(f"{self.name}: a package is read from {PYPI} and records what its metadata says")
            return
        if self.published is not None:
            raise ValueError(f"{self.name}: only a package records published metadata")
        if not self.sources:
            raise ValueError(f"{self.name}: name the licence file it was read from")
        bad = [source for source in self.sources if not _RAW_URL.fullmatch(source)]
        if bad:
            raise ValueError(f"{self.name}: {bad[0]} is not a file on a repository's default branch ({RAW}/owner/name/HEAD/path)")
        if len(set(self.sources)) != len(self.sources):
            raise ValueError(f"{self.name}: a licence file is named twice")

    def _check_exception(self) -> None:
        if not (self.reason or "").strip():
            raise ValueError(f"{self.name}: say why the software is an exception")
        if self.sources or self.published is not None:
            raise ValueError(f"{self.name}: an exception has no source to compare against")
        if not self.spdx.startswith("LicenseRef-") or osi.approved(self.spdx):
            raise ValueError(f"{self.name}: an exception's licence is a LicenseRef- identifier, not an approved one")


def _file(kind: Kind, name: str, spdx: str, repository: str, files: tuple[str, ...]) -> Entry:
    return Entry(kind=kind, name=name, spdx=spdx, sources=tuple(f"{RAW}/{repository}/HEAD/{file}" for file in files))


def image(name: str, spdx: str, repository: str, *files: str) -> Entry:
    return _file(Kind.IMAGE, name, spdx, repository, files)


def binary(name: str, spdx: str, repository: str, *files: str) -> Entry:
    return _file(Kind.BINARY, name, spdx, repository, files)


def provider(name: str, spdx: str, repository: str, *files: str) -> Entry:
    return _file(Kind.PROVIDER, name, spdx, repository, files)


def hook(name: str, spdx: str, repository: str, *files: str) -> Entry:
    return _file(Kind.HOOK, name, spdx, repository, files)


def collection(name: str, spdx: str, repository: str, *files: str) -> Entry:
    return _file(Kind.COLLECTION, name, spdx, repository, files)


def action(name: str, spdx: str, repository: str, *files: str) -> Entry:
    return _file(Kind.ACTION, name, spdx, repository, files)


def python(name: str, spdx: str, published: str | None = None) -> Entry:
    return Entry(kind=Kind.PYTHON, name=name, spdx=spdx, sources=(PYPI,), published=published or spdx)


def validate(entries: tuple[Entry, ...]) -> None:
    """Raise ValueError when two entries name one pin, or the exceptions are not the two the decision names."""
    seen: set[tuple[Kind, str]] = set()
    for entry in entries:
        if entry.key in seen:
            raise ValueError(f"{entry.kind.value} {entry.name} has two entries")
        seen.add(entry.key)
    named = sorted(entry.name for entry in entries if entry.kind is Kind.EXCEPTION)
    if named != sorted(EXCEPTION_NAMES):
        raise ValueError(f"the exceptions are {', '.join(EXCEPTION_NAMES)} and no others, not {', '.join(named) or 'none'}")


ENTRIES: tuple[Entry, ...] = (
    # Images: the licence file of the repository the image is built from. An image with no such file is read from the project it packages.
    image("ghcr.io/lissy93/dashy", "MIT", "Lissy93/dashy", "LICENSE"),
    image("openbao/openbao", "MPL-2.0", "openbao/openbao", "LICENSE"),
    image("smallstep/step-ca", "Apache-2.0", "smallstep/certificates", "LICENSE"),
    image("smallstep/step-cli", "Apache-2.0", "smallstep/cli", "LICENSE"),
    image("curlimages/curl", "curl", "curl/curl", "COPYING"),
    image("ghcr.io/11notes/kms", "MIT", "11notes/docker-kms", "LICENSE"),
    image("ghcr.io/11notes/kms-gui", "MIT", "11notes/docker-kms-gui", "LICENSE"),
    image("ghcr.io/chrislusf/seaweedfs", "Apache-2.0", "seaweedfs/seaweedfs", "LICENSE"),
    image("ghcr.io/henrygd/beszel/beszel", "MIT", "henrygd/beszel", "LICENSE"),
    image("ghcr.io/henrygd/beszel/beszel-agent", "MIT", "henrygd/beszel", "LICENSE"),
    image("ghcr.io/itzg/minecraft-server", "Apache-2.0", "itzg/docker-minecraft-server", "LICENSE"),
    image("rclone/rclone", "MIT", "rclone/rclone", "COPYING"),
    image("ubuntu/squid", "GPL-2.0", "squid-cache/squid", "COPYING"),
    image("ubuntu/bind9", "MPL-2.0", "isc-projects/bind9", "LICENSE"),
    image("quxfoo/wastebin", "MIT", "matze/wastebin", "LICENSE"),
    image("twinproduction/gatus", "Apache-2.0", "TwiN/gatus", "LICENSE"),
    image("ghcr.io/wenenhoe/caddy-digitalocean", "MIT", "wenenhoe/homelab", "LICENSE"),
    image("ghcr.io/wenenhoe/gatus", "MIT", "wenenhoe/homelab", "LICENSE"),
    image("ghcr.io/wenenhoe/molecule-dind", "MIT", "wenenhoe/homelab", "LICENSE"),
    image("ghcr.io/wenenhoe/wastebin", "MIT", "wenenhoe/homelab", "LICENSE"),
    image("alpine", "MIT", "alpinelinux/docker-alpine", "LICENSE"),
    image("amazon/aws-cli", "Apache-2.0", "aws/aws-cli", "LICENSE.txt"),
    image("busybox", "Apache-2.0", "docker-library/busybox", "LICENSE"),
    image("caddy", "Apache-2.0", "caddyserver/caddy", "LICENSE"),
    image("hello-world", "MIT", "docker-library/hello-world", "LICENSE"),
    image("ubuntu", "Apache-2.0", "tianon/docker-brew-ubuntu-core", "LICENSE"),
    image("ghcr.io/alam00000/bentopdf-simple", "AGPL-3.0", "alam00000/bentopdf", "LICENSE"),
    image("ghcr.io/bluemap-minecraft/bluemap", "MIT", "bluemap-minecraft/BlueMap", "LICENSE"),
    image("ghcr.io/imputnet/cobalt", "AGPL-3.0", "imputnet/cobalt", "LICENSE"),
    image("ghcr.io/itzg/mc-backup", "MIT", "itzg/docker-mc-backup", "LICENSE.txt"),
    image("ghcr.io/librespeed/speedtest", "LGPL-3.0", "librespeed/speedtest", "LICENSE"),
    image("ghcr.io/lldap/lldap", "GPL-3.0", "lldap/lldap", "LICENSE"),
    image("ghcr.io/mermaid-js/mermaid-cli/mermaid-cli", "MIT", "mermaid-js/mermaid-cli", "LICENSE"),
    image("ghcr.io/offen/docker-volume-backup", "MPL-2.0", "offen/docker-volume-backup", "LICENSE"),
    image("ghcr.io/renovatebot/renovate", "AGPL-3.0", "renovatebot/renovate", "license"),
    image("ghcr.io/getshlink/shlink", "MIT", "getshlink/shlink", "LICENSE"),
    image("ghcr.io/getshlink/shlink-web-client", "MIT", "getshlink/shlink-web-client", "LICENSE"),
    image("ghcr.io/sigstore/cosign/cosign", "Apache-2.0", "sigstore/cosign", "LICENSE"),
    image("ghcr.io/tecnativa/docker-socket-proxy", "Apache-2.0", "Tecnativa/docker-socket-proxy", "LICENSE.txt"),
    image("ghcr.io/tinyauthapp/tinyauth", "AGPL-3.0", "tinyauthapp/tinyauth", "LICENSE"),
    image("ghcr.io/hadolint/hadolint", "GPL-3.0", "hadolint/hadolint", "LICENSE"),
    image("rhysd/actionlint", "MIT", "rhysd/actionlint", "LICENSE.txt"),
    image("zavoloklom/dclint", "MIT", "zavoloklom/docker-compose-linter", "LICENSE"),
    # Release binaries pinned by checksum.
    binary("uv", "Apache-2.0 OR MIT", "astral-sh/uv", "LICENSE-APACHE", "LICENSE-MIT"),
    binary("rclone", "MIT", "rclone/rclone", "COPYING"),
    binary("openbao-cli", "MPL-2.0", "openbao/openbao", "LICENSE"),
    binary("opnsense-image", "BSD-2-Clause", "opnsense/core", "LICENSE"),
    # OpenTofu providers.
    provider("bpg/proxmox", "MPL-2.0", "bpg/terraform-provider-proxmox", "LICENSE"),
    # Pre-commit hooks.
    hook("gitleaks/gitleaks", "MIT", "gitleaks/gitleaks", "LICENSE"),
    hook("pre-commit/pre-commit-hooks", "MIT", "pre-commit/pre-commit-hooks", "LICENSE"),
    hook("adrienverge/yamllint", "GPL-3.0", "adrienverge/yamllint", "LICENSE"),
    hook("ansible/ansible-lint", "GPL-3.0", "ansible/ansible-lint", "COPYING"),
    hook("astral-sh/ruff-pre-commit", "Apache-2.0 OR MIT", "astral-sh/ruff-pre-commit", "LICENSE-APACHE", "LICENSE-MIT"),
    hook("docker-compose-linter/pre-commit-dclint", "MIT", "docker-compose-linter/pre-commit-dclint", "LICENSE"),
    hook("hadolint/hadolint", "GPL-3.0", "hadolint/hadolint", "LICENSE"),
    hook("shellcheck-py/shellcheck-py", "MIT", "shellcheck-py/shellcheck-py", "LICENSE"),
    hook("rhysd/actionlint", "MIT", "rhysd/actionlint", "LICENSE.txt"),
    hook("zizmorcore/zizmor-pre-commit", "MIT", "zizmorcore/zizmor-pre-commit", "LICENSE"),
    hook("DavidAnson/markdownlint-cli2", "MIT", "DavidAnson/markdownlint-cli2", "LICENSE"),
    # Ansible collections.
    collection("community.docker", "GPL-3.0", "ansible-collections/community.docker", "COPYING"),
    collection("ansible.posix", "GPL-3.0", "ansible-collections/ansible.posix", "COPYING"),
    collection("amazon.aws", "GPL-3.0", "ansible-collections/amazon.aws", "COPYING"),
    collection("community.aws", "GPL-3.0", "ansible-collections/community.aws", "COPYING"),
    collection("community.hashi_vault", "GPL-3.0", "ansible-collections/community.hashi_vault", "LICENSE"),
    collection("community.crypto", "GPL-3.0", "ansible-collections/community.crypto", "COPYING"),
    collection("konstruktoid.hardening", "Apache-2.0", "konstruktoid/ansible-collection-hardening", "LICENSE"),
    collection("community.general", "GPL-3.0", "ansible-collections/community.general", "COPYING"),
    collection("O-X-L/ansible-opnsense", "GPL-3.0", "O-X-L/ansible-opnsense", "LICENSE.txt"),
    # GitHub Actions.
    action("actions/attest", "MIT", "actions/attest", "LICENSE"),
    action("actions/cache", "MIT", "actions/cache", "LICENSE"),
    action("actions/checkout", "MIT", "actions/checkout", "LICENSE"),
    action("actions/create-github-app-token", "MIT", "actions/create-github-app-token", "LICENSE"),
    action("actions/deploy-pages", "MIT", "actions/deploy-pages", "LICENSE"),
    action("actions/download-artifact", "MIT", "actions/download-artifact", "LICENSE"),
    action("actions/upload-artifact", "MIT", "actions/upload-artifact", "LICENSE"),
    action("actions/upload-pages-artifact", "MIT", "actions/upload-pages-artifact", "LICENSE"),
    action("aquasecurity/trivy-action", "Apache-2.0", "aquasecurity/trivy-action", "LICENSE"),
    action("astral-sh/setup-uv", "MIT", "astral-sh/setup-uv", "LICENSE"),
    action("docker/build-push-action", "Apache-2.0", "docker/build-push-action", "LICENSE"),
    action("docker/login-action", "Apache-2.0", "docker/login-action", "LICENSE"),
    action("docker/setup-buildx-action", "Apache-2.0", "docker/setup-buildx-action", "LICENSE"),
    action("dorny/paths-filter", "MIT", "dorny/paths-filter", "LICENSE"),
    action("github/codeql-action", "MIT", "github/codeql-action", "LICENSE"),
    action("opentofu/setup-opentofu", "MPL-2.0", "opentofu/setup-opentofu", "LICENSE"),
    action("renovatebot/github-action", "AGPL-3.0", "renovatebot/github-action", "license"),
    # Locked Python packages, as their published metadata words the licence. Metadata that says `PSF-2.0` or `PSF` names the
    # Python Software Foundation licence, which OSI approved as `Python-2.0`; SPDX's own `PSF-2.0` is not on OSI's list.
    python("aiohappyeyeballs", "Python-2.0", "PSF-2.0"),
    python("aiohttp", "Apache-2.0 AND MIT"),
    python("aiosignal", "Apache-2.0", "Apache 2.0"),
    python("annotated-types", "MIT"),
    python("ansible-compat", "MIT"),
    python("ansible-core", "GPL-3.0-or-later"),
    python("anyio", "MIT"),
    python("asn1crypto", "MIT"),
    python("attrs", "MIT"),
    python("b2sdk", "MIT"),
    python("bcrypt", "Apache-2.0"),
    python("bracex", "MIT"),
    python("certifi", "MPL-2.0"),
    python("cffi", "MIT-0"),
    python("cfgv", "MIT"),
    python("charset-normalizer", "MIT"),
    python("circuitbreaker", "BSD-3-Clause"),
    python("click", "BSD-3-Clause"),
    python("colorama", "BSD-3-Clause", "BSD License"),
    python("crc32c", "LGPL-2.1-or-later"),
    python("croniter", "MIT"),
    python("cryptography", "Apache-2.0 OR BSD-3-Clause"),
    python("distlib", "Python-2.0", "PSF-2.0"),
    python("distro", "Apache-2.0", "Apache License, Version 2.0"),
    python("docker", "Apache-2.0"),
    python("enrich", "MIT"),
    python("execnet", "MIT"),
    python("filelock", "MIT"),
    python("frozenlist", "Apache-2.0"),
    python("google-api-core", "Apache-2.0", "Apache 2.0"),
    python("google-auth", "Apache-2.0", "Apache 2.0"),
    python("google-cloud-compute", "Apache-2.0"),
    python("googleapis-common-protos", "Apache-2.0"),
    python("greenlet", "MIT AND Python-2.0", "MIT AND PSF-2.0"),
    python("grpcio", "Apache-2.0"),
    python("grpcio-status", "Apache-2.0"),
    python("h11", "MIT"),
    python("httpcore", "BSD-3-Clause"),
    python("httpx", "BSD-3-Clause"),
    python("hvac", "Apache-2.0"),
    python("identify", "MIT"),
    python("idna", "BSD-3-Clause"),
    python("iniconfig", "MIT"),
    python("invoke", "BSD-2-Clause"),
    python("jinja2", "BSD-3-Clause", "BSD License"),
    python("jsonschema", "MIT"),
    python("jsonschema-specifications", "MIT"),
    python("logfury", "BSD-3-Clause", "BSD"),
    python("markdown-it-py", "MIT", "MIT License"),
    python("markupsafe", "BSD-3-Clause"),
    python("mdurl", "MIT", "MIT License"),
    python("molecule", "MIT"),
    python("molecule-plugins", "MIT"),
    python("multidict", "Apache-2.0"),
    python("nodeenv", "BSD-2-Clause", "BSD"),
    python("oci", "Apache-2.0 OR UPL-1.0", "Apache Software License; Universal Permissive License (UPL)"),
    python("opentelemetry-api", "Apache-2.0"),
    python("packaging", "Apache-2.0 OR BSD-2-Clause"),
    python("paramiko", "LGPL-2.1"),
    python("platformdirs", "MIT"),
    python("playwright", "Apache-2.0"),
    python("pluggy", "MIT"),
    python("pre-commit", "MIT"),
    python("propcache", "Apache-2.0"),
    python("proto-plus", "Apache-2.0", "Apache 2.0"),
    python("protobuf", "BSD-3-Clause"),
    python("pyasn1", "BSD-2-Clause"),
    python("pyasn1-modules", "BSD-2-Clause", "BSD"),
    python("pycparser", "BSD-3-Clause"),
    python("pygments", "BSD-2-Clause"),
    python("pyjwt", "MIT"),
    python("pynacl", "Apache-2.0"),
    python("pyopenssl", "Apache-2.0"),
    python("pytest", "MIT"),
    python("pytest-xdist", "MIT"),
    python("python-dateutil", "Apache-2.0 OR BSD-3-Clause", "Dual License"),
    python("python-discovery", "MIT"),
    python("python-pkcs11", "MIT"),
    python("pytz", "MIT"),
    python("pywin32", "Python-2.0", "PSF"),
    python("pyyaml", "MIT"),
    python("referencing", "MIT"),
    python("requests", "Apache-2.0"),
    python("resolvelib", "ISC", "ISC License"),
    python("rich", "MIT"),
    python("rpds-py", "MIT"),
    python("selinux", "MIT", "MIT license"),
    python("six", "MIT"),
    python("subprocess-tee", "MIT"),
    python("typing-extensions", "Python-2.0", "PSF-2.0"),
    python("urllib3", "MIT"),
    python("virtualenv", "MIT"),
    python("wcmatch", "MIT"),
    python("yarl", "Apache-2.0"),
    # The two exceptions of ADR 0090.
    Entry(
        kind=Kind.EXCEPTION,
        name="minecraft-server",
        spdx="LicenseRef-Mojang-EULA",
        reason="the Minecraft server that itzg/minecraft-server downloads at runtime is under Mojang's EULA, which the wrapper's licence file does not show",
    ),
    Entry(
        kind=Kind.EXCEPTION,
        name="windows-guest-os",
        spdx="LicenseRef-Proprietary",
        reason="the guest operating system of the Windows virtual machines is proprietary, and the desktop machines run it because they are for using it",
    ),
)
