"""Whether the Ansible collections `requirements.yml` names are installed, which a playbook run needs and a probe asks before it is tried."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from land_series.run import CommandError, run

PROBE_SECONDS = 300


def required_collections(requirements: str) -> list[str]:
    """The collections `requirements.yml` names. One pinned by a git URL has no name to read, so it is not among them."""
    entries = yaml.safe_load(requirements).get("collections", [])
    return [entry["name"] for entry in entries if "://" not in entry["name"]]


def installed_collections(listing: str) -> set[str]:
    """The collections in the JSON of `ansible-galaxy collection list --format json`."""
    return {name for found in json.loads(listing).values() for name in found}


def ansible_collections(ansible_dir: Path) -> str | None:
    try:
        wanted = required_collections((ansible_dir / "requirements.yml").read_text())
        done = run(["uv", "run", "ansible-galaxy", "collection", "list", "--format", "json"], cwd=ansible_dir, timeout=PROBE_SECONDS)
    except (CommandError, OSError) as error:
        return str(error)
    if done.returncode != 0:
        return f"`ansible-galaxy collection list` failed: {done.output.splitlines()[-1] if done.output else 'no output'}"
    try:
        missing = sorted(set(wanted) - installed_collections(done.text))
    except (ValueError, AttributeError) as error:
        return f"the list of collections cannot be read: {error}"
    return f"not installed: {', '.join(missing)}" if missing else None
