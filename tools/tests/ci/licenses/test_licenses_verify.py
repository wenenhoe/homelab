"""Tests for ci.licenses.verify.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from ci.licenses import pins, registry, sources, verify
from ci.licenses.pins import Pin
from ci.licenses.registry import PYPI, Entry, Kind

DIGEST = "sha256:" + "a" * 64
OLD = "sha256:" + "b" * 64


def exceptions() -> tuple[Entry, ...]:
    return tuple(Entry(kind=Kind.EXCEPTION, name=name, spdx="LicenseRef-Terms", reason="its terms are not open source") for name in registry.EXCEPTION_NAMES)


TOOL = registry.image("ghcr.io/owner/tool", "MIT", "owner/tool", "LICENSE")
BOTH = registry.binary("uv", "Apache-2.0 OR MIT", "owner/uv", "LICENSE-APACHE", "LICENSE-MIT")
PACKAGE = registry.python("pkg", "BSD-3-Clause", "BSD License")
TOOL_PIN = Pin(Kind.IMAGE, "ghcr.io/owner/tool", DIGEST)
BOTH_PIN = Pin(Kind.BINARY, "uv", "1.0")
PACKAGE_PIN = Pin(Kind.PYTHON, "pkg", "2.0")


def reading(files: dict[str, str] | None = None, packages: dict[str, str] | None = None):
    """Readers that answer from tables, and raise what the real ones raise for a source that is not in them."""

    def file_licence(url: str) -> str:
        if url not in (files or {}):
            raise sources.SourceError(f"{url}: HTTP 404")
        return (files or {})[url]

    def package_licence(url: str) -> str:
        if url not in (packages or {}):
            raise sources.SourceError(f"{url}: no package metadata")
        return (packages or {})[url]

    return file_licence, package_licence


class TestStanding:
    def test_a_registry_that_covers_the_pins_with_approved_licences_has_no_problem(self):
        assert verify.standing((TOOL, PACKAGE, *exceptions()), {TOOL_PIN, PACKAGE_PIN}) == []

    def test_a_pin_with_no_entry_has_no_licence_on_record(self):
        (problem,) = verify.standing(exceptions(), {TOOL_PIN})
        assert problem.startswith("image ghcr.io/owner/tool: the tree pins it and the registry has no entry")

    def test_an_entry_with_no_pin_is_evidence_about_nothing(self):
        (problem,) = verify.standing((TOOL, *exceptions()), set())
        assert problem == "image ghcr.io/owner/tool: the registry has an entry and nothing in the tree pins it"

    def test_an_exception_needs_no_pin(self):
        assert verify.standing(exceptions(), set()) == []

    @pytest.mark.parametrize(
        ("spdx", "message"),
        [
            pytest.param("BUSL-1.1", "BUSL-1.1 is not OSI-approved", id="source-available"),
            pytest.param("MIT AND PSF-2.0", "MIT AND PSF-2.0 is not OSI-approved", id="one-side-not-approved"),
            pytest.param("MIT;", "is not an SPDX expression", id="not-an-expression"),
        ],
    )
    def test_a_licence_that_is_not_approved_is_reported(self, spdx, message):
        entry = registry.image("ghcr.io/owner/tool", spdx, "owner/tool", "LICENSE")
        (problem,) = verify.standing((entry, *exceptions()), {TOOL_PIN})
        assert message in problem


class TestCompare:
    def test_a_file_that_reads_as_the_entrys_licence_matches(self):
        files, packages = reading({TOOL.sources[0]: "MIT"})
        assert verify.compare(TOOL, TOOL_PIN, files, packages) is None

    def test_a_licence_that_changed_is_what_differs(self):
        files, packages = reading({TOOL.sources[0]: "AGPL-3.0"})
        assert verify.compare(TOOL, TOOL_PIN, files, packages) == "the licence files read as AGPL-3.0 and the entry records MIT"

    def test_a_dual_licensed_project_matches_when_each_file_reads_as_one_of_them(self):
        apache, mit = BOTH.sources
        files, packages = reading({apache: "Apache-2.0", mit: "MIT"})
        assert verify.compare(BOTH, BOTH_PIN, files, packages) is None

    def test_a_dual_licensed_project_that_dropped_a_licence_differs(self):
        apache, mit = BOTH.sources
        files, packages = reading({apache: "Apache-2.0", mit: "Apache-2.0"})
        assert verify.compare(BOTH, BOTH_PIN, files, packages) == "the licence files read as Apache-2.0 and the entry records Apache-2.0 OR MIT"

    def test_a_file_that_is_missing_or_unknown_is_not_a_match(self):
        files, packages = reading()
        assert verify.compare(TOOL, TOOL_PIN, files, packages) == f"{TOOL.sources[0]}: HTTP 404"

    def test_a_package_matches_when_its_metadata_says_what_the_entry_recorded(self):
        files, packages = reading(packages={"https://pypi.org/pypi/pkg/2.0/json": "BSD License"})
        assert verify.compare(PACKAGE, PACKAGE_PIN, files, packages) is None

    def test_a_package_whose_metadata_changed_differs_even_when_it_is_still_an_approved_licence(self):
        files, packages = reading(packages={"https://pypi.org/pypi/pkg/2.0/json": "MIT"})
        assert verify.compare(PACKAGE, PACKAGE_PIN, files, packages) == "2.0 is published as 'MIT' and the entry records 'BSD License'"

    def test_a_package_is_read_at_the_version_the_tree_locks(self):
        asked: list[str] = []

        def package_licence(url: str) -> str:
            asked.append(url)
            return "BSD License"

        verify.compare(PACKAGE, PACKAGE_PIN, reading()[0], package_licence)
        assert asked == [PYPI.format(name="pkg", version="2.0")]


class TestChanged:
    def test_a_new_pin_and_a_pin_at_another_version_are_changed_and_one_held_as_it_was_is_not(self):
        held = Pin(Kind.IMAGE, "held", DIGEST)
        bumped = Pin(Kind.IMAGE, "bumped", DIGEST)
        added = Pin(Kind.ACTION, "owner/new", "c" * 40)
        before = {held, Pin(Kind.IMAGE, "bumped", OLD), Pin(Kind.ACTION, "owner/gone", "d" * 40)}
        assert verify.changed({held, bumped, added}, before) == [added, bumped]

    def test_nothing_changed_when_the_pins_are_the_same(self):
        assert verify.changed({TOOL_PIN}, {TOOL_PIN}) == []


class TestCheckPins:
    def test_each_pin_is_read_against_its_entry_and_what_differs_is_named(self):
        files, packages = reading({TOOL.sources[0]: "GPL-3.0"})
        problems = verify.check_pins((TOOL, PACKAGE), [TOOL_PIN], files, packages)
        assert problems == [f"image ghcr.io/owner/tool {DIGEST}: the licence files read as GPL-3.0 and the entry records MIT"]

    def test_a_pin_with_no_entry_is_left_to_the_standing_check(self):
        assert verify.check_pins((), [TOOL_PIN], *reading()) == []


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args], cwd=root, check=True, capture_output=True)


class TestBasePins:
    LOCK = '[[package]]\nname = "pkg"\nversion = "{version}"\nsource = {{ registry = "https://pypi.org/simple" }}\n'

    def test_the_pins_are_those_of_the_tree_at_the_revision_and_not_of_the_working_tree(self, root, monkeypatch):
        # The checksum pins that `discover` also reads are not in this fixture, so only the locked packages are listed.
        monkeypatch.setattr(verify, "discover", pins.python_packages)
        (root / "uv.lock").write_text(self.LOCK.format(version="1.0"))
        git(root, "init", "-q")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "base")
        (root / "uv.lock").write_text(self.LOCK.format(version="2.0"))
        assert verify.base_pins(root, "HEAD") == {Pin(Kind.PYTHON, "pkg", "1.0")}

    def test_a_revision_that_does_not_exist_is_an_error(self, root, monkeypatch):
        git(root, "init", "-q")
        with pytest.raises(subprocess.CalledProcessError):
            verify.base_pins(root, "no-such-revision")


class TestMain:
    def test_a_tree_the_registry_covers_passes(self, root, monkeypatch, capsys):
        monkeypatch.setattr(verify, "discover", lambda _root: {TOOL_PIN})
        assert verify.main([], root=root, entries=(TOOL, *exceptions())) == 0
        assert capsys.readouterr().out.splitlines() == ["1 pins, 3 entries, 0 read from their sources"]

    def test_a_problem_fails_the_run_and_is_an_annotation(self, root, monkeypatch, capsys):
        monkeypatch.setattr(verify, "discover", lambda _root: {TOOL_PIN})
        assert verify.main([], root=root, entries=exceptions()) == 1
        assert "::error::image ghcr.io/owner/tool: the tree pins it" in capsys.readouterr().out

    def test_all_reads_every_pin_and_a_difference_fails(self, root, monkeypatch, capsys):
        monkeypatch.setattr(verify, "discover", lambda _root: {TOOL_PIN, BOTH_PIN})
        read: list[list[Pin]] = []
        monkeypatch.setattr(verify, "check_pins", lambda entries, pins: read.append(pins) or [f"{pin.name}: differs" for pin in pins])
        assert verify.main(["--all"], root=root, entries=(TOOL, BOTH, *exceptions())) == 1
        assert [pin.name for pin in read[0]] == ["uv", "ghcr.io/owner/tool"]
        assert "::error::uv: differs" in capsys.readouterr().out

    def test_base_reads_only_the_pins_that_changed(self, root, monkeypatch, capsys):
        monkeypatch.setattr(verify, "discover", lambda _root: {TOOL_PIN, BOTH_PIN})
        monkeypatch.setattr(verify, "base_pins", lambda _root, revision: {BOTH_PIN} if revision == "abc123" else set())
        read: list[list[Pin]] = []
        monkeypatch.setattr(verify, "check_pins", lambda entries, pins: read.append(pins) or [])
        entries = (TOOL, BOTH, *exceptions())
        assert verify.main(["--base", "abc123"], root=root, entries=entries) == 0
        assert read == [[TOOL_PIN]]

    def test_a_registry_that_is_not_valid_stops_the_run(self, root):
        with pytest.raises(SystemExit) as stopped:
            verify.main([], root=root, entries=(TOOL,))
        assert stopped.value.code == 2

    def test_a_tree_whose_pins_cannot_be_listed_fails_the_run(self, root, capsys):
        assert verify.main([], root=root, entries=(TOOL, *exceptions())) == 1
        assert "::error::" in capsys.readouterr().err
