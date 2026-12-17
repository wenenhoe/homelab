"""Credential-shaped paths under a directory tree, and which of them the laptop may hold.

A path is credential-shaped by its name, its place or the first bytes of its content. Standard library only: it runs on the laptop, where
nothing else is installed.
"""

from __future__ import annotations

import base64
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

SNIFF_BYTES = 16384
HANDLE_BYTES = 65536
# Directories that hold installed packages and object stores, not what a person keeps. A walk of a profile is long enough without them.
PRUNED_NAMES = frozenset({"node_modules", "site-packages", "__pycache__"})
PRUNED_UNDER_GIT = frozenset({"objects", "lfs"})
# Directories, from the root, that hold other projects' files: collections, hook environments and package caches ship test keys of their own.
PRUNED_PREFIXES = (
    (".ansible", "collections"),
    (".cache", "pre-commit"),
    (".cache", "uv"),
    (".cache", "pip"),
    (".cargo", "registry"),
    (".npm",),
    (".nvm",),
    (".rustup",),
    ("go", "pkg"),
)

EXACT_NAMES = {
    ".vault-token": "openbao-token",
    ".bao-token": "openbao-token",
    ".openbao-token": "openbao-token",
    "openbao-controller-role-id": "openbao-approle",
    "openbao-controller-secret-id": "openbao-approle",
    "main-domain": "file-cache",
    "credentials.tfrc.json": "tofu-credential",
    "state-backend.env": "tofu-credential",
    "proxmox_vm_servers": "shared-ssh-key",
    "secring.gpg": "gpg-private-key",
    ".git-credentials": "git-credential",
    ".netrc": "git-credential",
    "_netrc": "git-credential",
    "rclone.conf": "cloud-credential",
    "application_default_credentials.json": "cloud-credential",
}
# The last directories of the path, then the name.
PATH_SUFFIXES = {
    (".aws", "credentials"): "cloud-credential",
    (".kube", "config"): "cloud-credential",
}
SUFFIXES = {
    ".tfvars": "tofu-credential",
    ".tfvars.json": "tofu-credential",
    ".tfstate": "tofu-state",
    ".tfstate.backup": "tofu-state",
    ".p12": "key-store",
    ".pfx": "key-store",
}
SSH_KEY_NAME = re.compile(r"id_(rsa|dsa|ecdsa|ed25519)(_sk)?")
SNIFFED_SUFFIXES = frozenset({".pem", ".key", ".pk8", ".p8", ".ppk", ".asc", ".gpg", ".pgp"})
SNIFFED_PARENTS = frozenset({".ssh", ".gnupg"})
PEM_PRIVATE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
OPENSSH_BEGIN = "-----BEGIN OPENSSH PRIVATE KEY-----"
OPENSSH_END = "-----END OPENSSH PRIVATE KEY-----"
OPENSSH_MAGIC = b"openssh-key-v1\0"


@dataclass(frozen=True)
class Found:
    """A credential-shaped path, relative to the root it was found under, with what it looks like."""

    path: str
    kind: str


@dataclass(frozen=True)
class Scan:
    root: Path
    files: int
    found: tuple[Found, ...]
    unreadable: tuple[str, ...]


@dataclass(frozen=True)
class Allowance:
    """A path the laptop may hold. With `security_key`, only a handle for a hardware-backed key counts."""

    label: str
    path: str
    security_key: bool = False


OPERATOR_HOST_KEY_HANDLES = (
    Allowance("operator-host key handle", ".ssh/operator_a", security_key=True),
    Allowance("operator-host key handle", ".ssh/operator_b", security_key=True),
)


def _head(path: Path, size: int) -> bytes:
    try:
        with path.open("rb") as handle:
            return handle.read(size)
    except OSError:
        return b""


def _kind_by_content(relative: PurePosixPath, head: bytes) -> str | None:
    text = head.decode("latin-1")
    if "PGP PRIVATE KEY BLOCK" in text:
        return "gpg-private-key"
    if "PuTTY-User-Key-File" in text or OPENSSH_BEGIN in text:
        return "ssh-private-key"
    if PEM_PRIVATE.search(text):
        return "ssh-private-key" if relative.parent.name == ".ssh" else "private-key"
    if relative.name == "hosts.yml" and relative.parent.name == "gh" and "oauth_token:" in text:
        return "github-token"
    return None


def classify(root: Path, relative: PurePosixPath) -> str | None:
    """What the file at `relative` under `root` is shaped like, or None. A public half (`.pub`) is not a credential."""
    name = relative.name.lower()
    if name.endswith(".pub"):
        return None
    if name in EXACT_NAMES:
        return EXACT_NAMES[name]
    parents = tuple(part.lower() for part in relative.parts[:-1])
    if relative.parent.name == "private-keys-v1.d":
        return "gpg-private-key"
    for suffix, kind in PATH_SUFFIXES.items():
        if parents[-len(suffix) + 1 :] == suffix[:-1] and name == suffix[-1]:
            return kind
    for suffix, kind in SUFFIXES.items():
        if name.endswith(suffix):
            return kind
    if SSH_KEY_NAME.fullmatch(name):
        return "ssh-private-key"
    in_sniffed_place = bool(parents) and parents[-1] in SNIFFED_PARENTS
    has_sniffed_suffix = os.path.splitext(name)[1] in SNIFFED_SUFFIXES
    is_gh_hosts = name == "hosts.yml" and bool(parents) and parents[-1] == "gh"
    if in_sniffed_place or has_sniffed_suffix or is_gh_hosts:
        return _kind_by_content(relative, _head(root.joinpath(*relative.parts), SNIFF_BYTES))
    return None


def _pruned(here: PurePosixPath, name: str) -> bool:
    """Whether the directory `name` inside `here` (relative to the root) is not looked into."""
    if name in PRUNED_NAMES or (here.name == ".git" and name in PRUNED_UNDER_GIT):
        return True
    path = tuple(part.casefold() for part in (*here.parts, name))
    return any(path == prefix for prefix in PRUNED_PREFIXES)


def scan_tree(root: Path) -> Scan:
    """Walk `root` without following links and collect what is credential-shaped. A directory that cannot be listed is reported, not skipped silently."""
    found: list[Found] = []
    unreadable: list[str] = []
    files = 0

    def on_error(error: OSError) -> None:
        unreadable.append(str(error.filename))

    for directory, subdirectories, names in os.walk(root, onerror=on_error):
        here = PurePosixPath(*Path(directory).relative_to(root).parts)
        subdirectories[:] = sorted(sub for sub in subdirectories if not _pruned(here, sub))
        for name in sorted(names):
            files += 1
            relative = here / name
            if (kind := classify(root, relative)) is not None:
                found.append(Found(relative.as_posix(), kind))
    return Scan(root, files, tuple(found), tuple(sorted(unreadable)))


def _read_string(blob: bytes, position: int) -> tuple[bytes, int]:
    start = position + 4
    if start > len(blob):
        raise ValueError("a length runs past the end of the key")
    (length,) = struct.unpack(">I", blob[position:start])
    if start + length > len(blob):
        raise ValueError("a string runs past the end of the key")
    return blob[start : start + length], start + length


def is_security_key_handle(data: bytes) -> bool:
    """Whether `data` is an OpenSSH private key file whose key is hardware-backed (`sk-ssh-ed25519@openssh.com` or `sk-ecdsa-...`).

    Such a file is a handle that is useless without the token.
    """
    lines = [line.strip() for line in data.decode("latin-1").strip().splitlines()]
    if len(lines) < 3 or lines[0] != OPENSSH_BEGIN or lines[-1] != OPENSSH_END:
        return False
    try:
        blob = base64.b64decode("".join(lines[1:-1]), validate=True)
        if not blob.startswith(OPENSSH_MAGIC):
            return False
        position = len(OPENSSH_MAGIC)
        for _ in range(3):  # cipher name, KDF name, KDF options
            _, position = _read_string(blob, position)
        public_key, _ = _read_string(blob, position + 4)  # past the key count
        key_type, _ = _read_string(public_key, 0)
    except ValueError:  # a single exception type: the laptop's Python may predate the unparenthesized form
        return False
    return key_type.startswith(b"sk-")


def allowances(coding_agent_keys: tuple[str, ...]) -> tuple[Allowance, ...]:
    """The two kinds of key the laptop may hold. The coding-agent host key is named by the one who runs the audit.

    A push credential or a GitHub token is not among them: a series lands from a host built for the run (docs/topics/engineering/landing-from-a-vm.md).
    """
    return (
        *OPERATOR_HOST_KEY_HANDLES,
        *(Allowance("coding-agent host key", path) for path in coding_agent_keys),
    )


@dataclass(frozen=True)
class Verdict:
    violations: tuple[Found, ...]
    allowed: tuple[tuple[Found, str], ...]


def judge(scan: Scan, permitted: tuple[Allowance, ...], case_insensitive: bool) -> Verdict:
    """Split what a scan found into what the laptop may hold, with the label of the allowance, and what it may not."""
    fold = str.casefold if case_insensitive else str
    by_path = {fold(allowance.path): allowance for allowance in permitted}
    violations: list[Found] = []
    allowed: list[tuple[Found, str]] = []
    for item in scan.found:
        allowance = by_path.get(fold(item.path))
        target = scan.root.joinpath(*PurePosixPath(item.path).parts)
        if allowance is None or target.is_symlink():
            violations.append(item)
        elif allowance.security_key and not is_security_key_handle(_head(target, HANDLE_BYTES)):
            violations.append(Found(item.path, "ssh-private-key (named as a security-key handle, but is not one)"))
        else:
            allowed.append((item, allowance.label))
    return Verdict(tuple(violations), tuple(allowed))
