"""Tests for ci.licenses.pins, and that every pin of this repository has a registry entry.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ci.images.remote import RemoteError
from ci.licenses import pins
from ci.licenses.pins import Pin
from ci.licenses.registry import ENTRIES, Kind

REPO_ROOT = Path(__file__).resolve().parents[4]
DIGEST = "sha256:" + "a" * 64
SHA = "b" * 40


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


class TestImages:
    @pytest.fixture(autouse=True)
    def renovate_config(self, root):
        write(root, ".github/renovate.json5", "{}")

    @pytest.mark.parametrize(
        ("reference", "name"),
        [
            pytest.param(f"ghcr.io/owner/tool:1.0@{DIGEST}", "ghcr.io/owner/tool", id="ghcr"),
            pytest.param(f"owner/tool:1.0@{DIGEST}", "owner/tool", id="docker-hub-namespace"),
            pytest.param(f"ubuntu:26.04@{DIGEST}", "ubuntu", id="official-image"),
            pytest.param("ghcr.io/owner/group/tool:2", "ghcr.io/owner/group/tool", id="nested"),
        ],
    )
    def test_an_image_is_named_the_way_the_registry_names_it(self, root, reference, name):
        write(root, "docker/app/compose.yaml", f"services:\n  app:\n    image: {reference}\n")
        assert [pin.name for pin in pins.images(root)] == [name]

    def test_a_tree_whose_images_cannot_be_listed_is_an_error(self, root):
        (root / ".github/renovate.json5").unlink()
        with pytest.raises(RemoteError, match=r"can't read \.github/renovate\.json5"):
            pins.images(root)

    def test_a_tag_and_a_digest_make_the_version_the_digest(self, root):
        write(root, "docker/app/compose.yaml", f"services:\n  app:\n    image: ghcr.io/owner/tool:1.0@{DIGEST}\n")
        assert pins.images(root) == {Pin(Kind.IMAGE, "ghcr.io/owner/tool", DIGEST)}


class TestPythonPackages:
    LOCK = (
        'version = 1\n\n[[package]]\nname = "homelab"\nversion = "0.1.0"\nsource = { virtual = "." }\n\n'
        '[[package]]\nname = "requests"\nversion = "2.34.2"\nsource = { registry = "https://pypi.org/simple" }\n'
        'dependencies = [{ name = "idna" }]\n\n[[package]]\nname = "idna"\nversion = "3.20"\nsource = { registry = "https://pypi.org/simple" }\n'
    )

    def test_the_packages_taken_from_an_index_are_pins_and_the_project_itself_is_not(self, root):
        write(root, "uv.lock", self.LOCK)
        assert pins.python_packages(root) == {Pin(Kind.PYTHON, "requests", "2.34.2"), Pin(Kind.PYTHON, "idna", "3.20")}

    def test_a_tree_with_no_lock_file_has_no_packages(self, root):
        assert pins.python_packages(root) == set()


class TestProviders:
    def test_a_provider_is_named_without_its_registry_and_held_at_its_locked_version(self, root):
        write(root, "tofu/scratch/ubuntu/.terraform.lock.hcl", 'provider "registry.opentofu.org/bpg/proxmox" {\n  version     = "0.99.0"\n  hashes = []\n}\n')
        assert pins.providers(root) == {Pin(Kind.PROVIDER, "bpg/proxmox", "0.99.0")}

    def test_a_lock_file_outside_the_tofu_tree_is_not_read(self, root):
        write(root, "docs/.terraform.lock.hcl", 'provider "registry.opentofu.org/bpg/proxmox" {\n  version = "0.99.0"\n}\n')
        assert pins.providers(root) == set()


class TestHooks:
    CONFIG = (
        "repos:\n"
        "  - repo: https://github.com/owner/tool.git\n    rev: v1.2.3\n    hooks:\n      - id: tool\n"
        "  - repo: https://github.com/other/linter\n    rev: v4.5.6\n    hooks:\n      - id: linter\n"
        "  - repo: local\n    hooks:\n      - id: mine\n"
    )

    def test_a_hook_repository_is_named_owner_and_repository_at_its_revision(self, root):
        write(root, ".pre-commit-config.yaml", self.CONFIG)
        assert pins.hooks(root) == {Pin(Kind.HOOK, "owner/tool", "v1.2.3"), Pin(Kind.HOOK, "other/linter", "v4.5.6")}


class TestCollections:
    REQUIREMENTS = (
        "---\ncollections:\n"
        '  - name: community.docker\n    version: "5.4.1"\n'
        "  # Pinned by commit.\n"
        "  - name: https://github.com/owner/ansible-thing.git\n    type: git\n    version: 5cec92ea25c8280a9913dfb958109f78ce930d00\n"
    )

    def test_a_galaxy_collection_is_named_as_galaxy_does_and_a_git_one_by_its_repository(self, root):
        write(root, "ansible/requirements.yml", self.REQUIREMENTS)
        assert pins.collections(root) == {
            Pin(Kind.COLLECTION, "community.docker", "5.4.1"),
            Pin(Kind.COLLECTION, "owner/ansible-thing", "5cec92ea25c8280a9913dfb958109f78ce930d00"),
        }

    def test_a_collection_without_a_version_is_not_a_pin(self, root):
        write(root, "ansible/requirements.yml", "collections:\n  - name: community.docker\n")
        assert pins.collections(root) == set()


class TestActions:
    WORKFLOW = (
        "jobs:\n  build:\n    steps:\n"
        f"      - uses: actions/checkout@{SHA} # v7\n"
        f"      - uses: actions/cache/restore@{SHA}\n"
        f"        uses: actions/cache/save@{'c' * 40}\n"
        "      - uses: ./.github/actions/local\n"
        "      - uses: docker://alpine:3\n"
        "      - uses: owner/tool@v1\n"
    )

    def test_an_action_is_named_by_its_repository_whatever_path_a_step_uses(self, root):
        write(root, ".github/workflows/ci.yml", self.WORKFLOW)
        assert {pin.name for pin in pins.actions(root)} == {"actions/checkout", "actions/cache"}

    def test_an_action_held_by_a_tag_and_not_a_commit_is_not_found(self, root):
        write(root, ".github/workflows/ci.yml", "      - uses: owner/tool@v1\n")
        assert pins.actions(root) == set()


class TestTheTree:
    def test_every_pin_has_a_registry_entry(self):
        held = {pin.key for pin in pins.discover(REPO_ROOT)}
        recorded = {entry.key for entry in ENTRIES}
        assert sorted((kind.value, name) for kind, name in held - recorded) == []

    def test_every_entry_but_the_exceptions_is_a_pin_of_the_tree(self):
        held = {pin.key for pin in pins.discover(REPO_ROOT)}
        recorded = {entry.key for entry in ENTRIES if entry.kind is not Kind.EXCEPTION}
        assert sorted((kind.value, name) for kind, name in recorded - held) == []
