"""Key files for the audit's tests: OpenSSH private keys built to the layout `PROTOCOL.key` in OpenSSH describes, and armored text."""

from __future__ import annotations

import base64
import struct

BEGIN = "-----BEGIN OPENSSH PRIVATE KEY-----"
END = "-----END OPENSSH PRIVATE KEY-----"


def armored(label: str, body: str = "MIIB") -> str:
    """ASCII-armored text of a kind named by `label`. It is put together here, since a literal private key block in a test file fails the secret scan."""
    return f"-----BEGIN {label}-----\n{body}\n-----END {label}-----\n"


def _string(value: bytes) -> bytes:
    return struct.pack(">I", len(value)) + value


def openssh_key_file(key_type: str, public_key: bytes = b"\x01" * 32) -> bytes:
    """An unencrypted OpenSSH key file for a key of `key_type`. The private section is a placeholder: only the public key's type is read."""
    public = _string(key_type.encode()) + _string(public_key)
    blob = b"openssh-key-v1\0" + _string(b"none") + _string(b"none") + _string(b"") + struct.pack(">I", 1) + _string(public) + _string(b"\x00" * 16)
    body = base64.encodebytes(blob).decode().replace("\n", "")
    wrapped = "\n".join(body[start : start + 70] for start in range(0, len(body), 70))
    return f"{BEGIN}\n{wrapped}\n{END}\n".encode()


SECURITY_KEY = openssh_key_file("sk-ssh-ed25519@openssh.com")
SOFTWARE_KEY = openssh_key_file("ssh-ed25519")
