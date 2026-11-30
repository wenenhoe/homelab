"""Filter for the seed state of a volume (roles/compose/tasks/seed_state.yaml).

`seed_tree_digest` reduces what `ansible.builtin.find` reports for a staging
tree to one checksum. `cp -a` copies each entry's owner, mode and, for a
directory, its setgid bit, so the digest covers those as well as the content: a
staged file whose mode alone changed is a tree that has to be seeded again.
"""

from __future__ import annotations

import hashlib

from ansible.errors import AnsibleFilterError


def seed_tree_digest(found: list[dict], root: str) -> str:
    """Return the sha256 of the entries `find` listed under `root`, by path, type, mode, owner and content."""
    if not isinstance(found, list):
        raise AnsibleFilterError(f"seed_tree_digest: expected the 'files' list of a find result, got {type(found).__name__}")
    prefix = root.rstrip("/") + "/"
    lines = []
    for entry in found:
        path = entry["path"]
        if not path.startswith(prefix):
            raise AnsibleFilterError(f"seed_tree_digest: '{path}' is not under '{root}'")
        if entry.get("isdir"):
            kind, checksum = "dir", ""
        elif entry.get("isreg"):
            if not entry.get("checksum"):
                raise AnsibleFilterError(f"seed_tree_digest: '{path}' has no checksum; run find with get_checksum")
            kind, checksum = "file", entry["checksum"]
        else:
            raise AnsibleFilterError(f"seed_tree_digest: '{path}' is neither a file nor a directory")
        lines.append("\0".join([path.removeprefix(prefix), kind, str(entry["mode"]), str(entry["uid"]), str(entry["gid"]), checksum]))
    return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


class FilterModule:
    def filters(self):
        return {"seed_tree_digest": seed_tree_digest}
