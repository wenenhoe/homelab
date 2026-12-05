"""Every pin the repository holds, found the way each kind of pin is written.

A pin is a name and the version it is held at, so a bump is a pin with the same name
and another version. Names are the ones `registry.py` keys its entries by:

- an image: the repository without its host when that is Docker Hub's, without
  `library/` for an official image, otherwise `host/repository`;
- a release binary: the name of its checksum entry;
- a Python package: the name `uv.lock` gives it;
- a provider: `namespace/type`;
- a hook: `owner/repository` of its repository on GitHub;
- a collection: its Galaxy name, or `owner/repository` for one taken from git;
- an action: `owner/repository`, whatever path inside it a step uses.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from ci.checksums import pins as checksum_pins
from ci.checksums.registry import ENTRIES as CHECKSUM_ENTRIES
from ci.images.remote import collect, parse_image
from ci.licenses.registry import Kind

_DOCKER_HUB = "registry-1.docker.io"
_SKIP_DIRS = {".git", ".ansible", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".terraform"}
_READ_ERRORS = (OSError, UnicodeDecodeError)

_LOCKED_PACKAGE = re.compile(r'^\[\[package\]\]\nname = "(?P<name>[^"\n]+)"\nversion = "(?P<version>[^"\n]+)"\nsource = (?P<source>[^\n]*)$', re.MULTILINE)
_LOCKED_PROVIDER = re.compile(r'^provider "registry\.opentofu\.org/(?P<name>[^"/]+/[^"/]+)" \{\n\s*version\s*=\s*"(?P<version>[^"\n]+)"', re.MULTILINE)
_HOOK = re.compile(r"^\s*-?\s*repo:\s*https://github\.com/(?P<name>[^/\s]+/[^/\s]+?)(?:\.git)?\s*\n\s*rev:\s*(?P<version>\S+)", re.MULTILINE)
_COLLECTION = re.compile(r"^[ \t]*-[ \t]+name:[ \t]*(?P<name>\S+)[ \t]*\n(?P<rest>(?:[ \t]+[^\s-][^\n]*\n)*)", re.MULTILINE)
_GIT_NAME = re.compile(r"https://github\.com/(?P<name>[^/\s]+/[^/\s]+?)(?:\.git)?")
_ACTION = re.compile(r"^\s*(?:-\s*)?uses:\s*(?P<name>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:/[^\s@]*)?@(?P<version>[0-9a-f]{40})\b", re.MULTILINE)


@dataclass(frozen=True)
class Pin:
    kind: Kind
    name: str
    version: str

    @property
    def key(self) -> tuple[Kind, str]:
        return self.kind, self.name

    @property
    def sort_key(self) -> tuple[str, str, str]:
        return self.kind.value, self.name, self.version


def _read(path: Path) -> str | None:
    try:
        return path.read_text()
    except _READ_ERRORS:
        return None


def _walk(root: Path, tree: str):
    for dirpath, dirnames, filenames in os.walk(root / tree):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def images(root: Path) -> set[Pin]:
    found: set[Pin] = set()
    for text in collect(root).images:
        image = parse_image(text)
        name = image.repository.removeprefix("library/") if image.registry == _DOCKER_HUB else f"{image.registry}/{image.repository}"
        found.add(Pin(Kind.IMAGE, name, image.reference))
    return found


def binaries(root: Path) -> set[Pin]:
    found: set[Pin] = set()
    for entry in CHECKSUM_ENTRIES:
        version = checksum_pins.read_value(root, entry.version)
        found.add(Pin(Kind.BINARY, entry.name, version))
    return found


def python_packages(root: Path) -> set[Pin]:
    """The packages `uv.lock` takes from an index; the project itself is not one."""
    text = _read(root / "uv.lock") or ""
    return {Pin(Kind.PYTHON, m["name"], m["version"]) for m in _LOCKED_PACKAGE.finditer(text) if "registry" in m["source"]}


def providers(root: Path) -> set[Pin]:
    found: set[Pin] = set()
    for path in _walk(root, "tofu"):
        if path.name == ".terraform.lock.hcl":
            found |= {Pin(Kind.PROVIDER, m["name"], m["version"]) for m in _LOCKED_PROVIDER.finditer(_read(path) or "")}
    return found


def hooks(root: Path) -> set[Pin]:
    text = _read(root / ".pre-commit-config.yaml") or ""
    return {Pin(Kind.HOOK, m["name"], m["version"]) for m in _HOOK.finditer(text)}


def collections(root: Path) -> set[Pin]:
    found: set[Pin] = set()
    for path in _walk(root, "ansible"):
        if path.name != "requirements.yml":
            continue
        for item in _COLLECTION.finditer(_read(path) or ""):
            name, rest = item["name"], item["rest"]
            version = re.search(r"^\s*version:\s*[\"']?([^\s\"']+)", rest, re.MULTILINE)
            git = _GIT_NAME.fullmatch(name)
            if version is None:
                continue
            found.add(Pin(Kind.COLLECTION, git["name"] if git else name, version.group(1)))
    return found


def actions(root: Path) -> set[Pin]:
    found: set[Pin] = set()
    for path in _walk(root, ".github"):
        if path.suffix in (".yml", ".yaml"):
            found |= {Pin(Kind.ACTION, m["name"], m["version"]) for m in _ACTION.finditer(_read(path) or "")}
    return found


def discover(root: Path) -> set[Pin]:
    """Every pin of every kind in the checkout at `root`."""
    return images(root) | binaries(root) | python_packages(root) | providers(root) | hooks(root) | collections(root) | actions(root)
