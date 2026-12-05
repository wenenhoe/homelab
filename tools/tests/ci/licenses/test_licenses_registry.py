"""Tests for ci.licenses.registry.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import pytest
from ci.licenses import osi, registry
from ci.licenses.registry import ENTRIES, EXCEPTION_NAMES, PYPI, Entry, Kind

FILE = f"{registry.RAW}/owner/tool/HEAD/LICENSE"


def exception(name: str = "software") -> Entry:
    return Entry(kind=Kind.EXCEPTION, name=name, spdx="LicenseRef-Terms", reason="its terms are not an open source licence")


class TestFileEntry:
    def test_a_file_entry_reads_the_default_branch_of_the_repository(self):
        entry = registry.action("owner/tool", "MIT", "owner/tool", "LICENSE")
        assert entry.sources == (FILE,)
        assert entry.key == (Kind.ACTION, "owner/tool")

    def test_a_dual_licensed_project_names_each_file(self):
        entry = registry.binary("tool", "Apache-2.0 OR MIT", "owner/tool", "LICENSE-APACHE", "LICENSE-MIT")
        assert [source.rsplit("/", 1)[1] for source in entry.sources] == ["LICENSE-APACHE", "LICENSE-MIT"]

    @pytest.mark.parametrize(
        ("sources", "match"),
        [
            pytest.param((), "name the licence file", id="none"),
            pytest.param((f"{registry.RAW}/owner/tool/v1.2.3/LICENSE",), "not a file on a repository's default branch", id="a-tag"),
            pytest.param((f"{registry.RAW}/owner/tool/main/LICENSE",), "not a file on a repository's default branch", id="a-named-branch"),
            pytest.param(("https://example.org/LICENSE",), "not a file on a repository's default branch", id="another-host"),
            pytest.param((FILE, FILE), "named twice", id="twice"),
        ],
    )
    def test_a_source_that_does_not_name_a_default_branch_file_is_refused(self, sources, match):
        with pytest.raises(ValueError, match=match):
            Entry(kind=Kind.IMAGE, name="tool", spdx="MIT", sources=sources)

    def test_published_metadata_belongs_to_a_package(self):
        with pytest.raises(ValueError, match="only a package records published metadata"):
            Entry(kind=Kind.IMAGE, name="tool", spdx="MIT", sources=(FILE,), published="MIT License")

    @pytest.mark.parametrize(("name", "spdx"), [("", "MIT"), ("  ", "MIT"), ("tool", ""), ("tool", " ")])
    def test_a_pin_and_a_licence_are_both_named(self, name, spdx):
        with pytest.raises(ValueError, match="name the pin and its licence"):
            Entry(kind=Kind.IMAGE, name=name, spdx=spdx, sources=(FILE,))


class TestPackageEntry:
    def test_a_package_records_what_its_metadata_says_and_defaults_to_the_licence(self):
        assert registry.python("tool", "MIT").published == "MIT"
        assert registry.python("tool", "BSD-3-Clause", "BSD License").published == "BSD License"

    def test_a_package_is_read_from_the_index(self):
        assert registry.python("tool", "MIT").sources == (PYPI,)

    @pytest.mark.parametrize(
        "kwargs",
        [
            pytest.param({"sources": (FILE,), "published": "MIT"}, id="a-file-source"),
            pytest.param({"sources": (PYPI,), "published": None}, id="nothing-published"),
            pytest.param({"sources": (PYPI,), "published": " "}, id="a-blank-publication"),
        ],
    )
    def test_a_package_entry_that_is_not_read_from_the_index_is_refused(self, kwargs):
        with pytest.raises(ValueError, match="records what its metadata says"):
            Entry(kind=Kind.PYTHON, name="tool", spdx="MIT", **kwargs)

    def test_only_an_exception_has_a_reason(self):
        with pytest.raises(ValueError, match="only an exception has a reason"):
            Entry(kind=Kind.PYTHON, name="tool", spdx="MIT", sources=(PYPI,), published="MIT", reason="why")


class TestExceptionEntry:
    def test_an_exception_has_a_reason_and_a_reference_for_a_licence(self):
        assert exception().reason

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            pytest.param({"reason": None}, "say why", id="no-reason"),
            pytest.param({"reason": "  "}, "say why", id="blank-reason"),
            pytest.param({"sources": (FILE,)}, "no source to compare against", id="a-source"),
            pytest.param({"spdx": "MIT"}, "not an approved one", id="an-approved-licence"),
            pytest.param({"spdx": "Proprietary"}, "LicenseRef- identifier", id="not-a-reference"),
        ],
    )
    def test_an_exception_that_is_not_complete_is_refused(self, kwargs, match):
        base = {"kind": Kind.EXCEPTION, "name": "software", "spdx": "LicenseRef-Terms", "reason": "its terms are not open source"}
        with pytest.raises(ValueError, match=match):
            Entry(**(base | kwargs))


class TestValidate:
    def test_two_entries_for_one_pin_are_refused(self):
        twice = (registry.action("owner/tool", "MIT", "owner/tool", "LICENSE"), registry.action("owner/tool", "MIT", "owner/tool", "LICENSE.md"))
        with pytest.raises(ValueError, match="action owner/tool has two entries"):
            registry.validate((*twice, *[exception(name) for name in EXCEPTION_NAMES]))

    def test_a_name_may_be_used_by_two_kinds(self):
        entries = (registry.action("tool", "MIT", "owner/tool", "LICENSE"), registry.binary("tool", "MIT", "owner/tool", "LICENSE"))
        registry.validate((*entries, *[exception(name) for name in EXCEPTION_NAMES]))
        assert len({entry.key for entry in entries}) == 2

    @pytest.mark.parametrize(
        "names",
        [
            pytest.param((), id="none"),
            pytest.param(("minecraft-server",), id="one-of-two"),
            pytest.param(("minecraft-server", "windows-guest-os", "another"), id="a-third"),
            pytest.param(("minecraft-server", "another"), id="another-in-place-of-one"),
        ],
    )
    def test_the_exceptions_are_the_two_the_decision_names_and_no_others(self, names):
        with pytest.raises(ValueError, match="the exceptions are minecraft-server, windows-guest-os and no others"):
            registry.validate(tuple(exception(name) for name in names))


class TestTheRegistry:
    def test_no_pin_has_two_entries(self):
        registry.validate(ENTRIES)
        assert len({entry.key for entry in ENTRIES}) == len(ENTRIES)

    def test_the_exceptions_are_the_two_of_the_decision_each_with_its_reason(self):
        found = {entry.name: entry.reason for entry in ENTRIES if entry.kind is Kind.EXCEPTION}
        assert sorted(found) == sorted(EXCEPTION_NAMES)
        assert all(found.values())

    @pytest.mark.parametrize("name", ["itzg/mc-backup", "docker-compose-linter", "croniter", "curl"])
    def test_the_software_the_decision_checked_by_hand_is_recorded_as_approved(self, name):
        found = [e for e in ENTRIES if name in e.name or name in "".join(e.sources)]
        assert found
        assert all(osi.approved(entry.spdx) for entry in found)

    def test_every_licence_on_record_is_osi_approved(self):
        assert [entry.name for entry in ENTRIES if entry.kind is not Kind.EXCEPTION and not osi.approved(entry.spdx)] == []

    def test_a_package_published_as_the_psf_licence_is_recorded_as_python_2_0(self):
        psf = [entry for entry in ENTRIES if entry.kind is Kind.PYTHON and "PSF" in (entry.published or "")]
        assert sorted(entry.name for entry in psf) == ["aiohappyeyeballs", "distlib", "greenlet", "pywin32", "typing-extensions"]
        assert all("Python-2.0" in entry.spdx and "PSF" not in entry.spdx for entry in psf)
