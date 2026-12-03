"""Unit tests for openbao_utils.diff.

Run via `uv run pytest tools/tests/ -v`. Real tmp directories with
real files - this tool is pure filesystem comparison, no Vault
involved, so no mocking needed.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from openbao_utils import diff


@pytest.fixture
def dirs(tmp_path_factory: pytest.TempPathFactory) -> SimpleNamespace:
    tmp = tmp_path_factory.mktemp("diff")
    dir_a = tmp / "a"
    dir_b = tmp / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    return SimpleNamespace(tmp=tmp, dir_a=dir_a, dir_b=dir_b)


def _write(d: Path, name: str, value: str) -> None:
    (d / name).write_text(value)


class TestDiff:
    def test_identical_directories_return_zero(self, dirs):
        _write(dirs.dir_a, "key1", "same-value")
        _write(dirs.dir_b, "key1", "same-value")
        rc = diff._compare(dirs.dir_a, dirs.dir_b, set())
        assert rc == 0

    def test_differing_value_returns_one(self, dirs):
        _write(dirs.dir_a, "key1", "old-value")
        _write(dirs.dir_b, "key1", "new-value")
        rc = diff._compare(dirs.dir_a, dirs.dir_b, set())
        assert rc == 1

    def test_key_only_in_a_returns_one(self, dirs):
        _write(dirs.dir_a, "orphan-key", "value")
        _write(dirs.dir_a, "shared", "x")
        _write(dirs.dir_b, "shared", "x")
        rc = diff._compare(dirs.dir_a, dirs.dir_b, set())
        assert rc == 1

    def test_key_only_in_b_returns_one(self, dirs):
        _write(dirs.dir_a, "shared", "x")
        _write(dirs.dir_b, "shared", "x")
        _write(dirs.dir_b, "new-key", "value")
        rc = diff._compare(dirs.dir_a, dirs.dir_b, set())
        assert rc == 1

    def test_ignored_key_does_not_affect_verdict_even_if_it_differs(self, dirs):
        _write(dirs.dir_a, "rotated-key", "old-value")
        _write(dirs.dir_b, "rotated-key", "new-value")
        _write(dirs.dir_a, "shared", "x")
        _write(dirs.dir_b, "shared", "x")
        rc = diff._compare(dirs.dir_a, dirs.dir_b, {"rotated-key"})
        assert rc == 0

    def test_ignored_key_only_present_in_one_side_does_not_affect_verdict(self, dirs):
        _write(dirs.dir_a, "dropped-key", "value")
        _write(dirs.dir_a, "shared", "x")
        _write(dirs.dir_b, "shared", "x")
        rc = diff._compare(dirs.dir_a, dirs.dir_b, {"dropped-key"})
        assert rc == 0

    def test_never_prints_a_secret_value(self, dirs):
        _write(dirs.dir_a, "key1", "super-secret-value-a")
        _write(dirs.dir_b, "key1", "super-secret-value-b")
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            diff._compare(dirs.dir_a, dirs.dir_b, set())

        output = buf.getvalue()
        assert "super-secret-value-a" not in output
        assert "super-secret-value-b" not in output
        assert "key1" in output

    def test_main_rejects_a_non_directory_argument(self, dirs):
        from unittest.mock import patch

        with patch.object(sys, "argv", ["diff.py", str(dirs.dir_a), str(dirs.tmp / "nope")]):
            rc = diff.main()
        assert rc == 2


class TestReport:
    """What the operator reads: which keys matched, which differ, which are on one side only, and the verdict."""

    def test_every_key_is_listed_under_the_heading_that_names_its_state(self, dirs, capsys):
        _write(dirs.dir_a, "same", "x")
        _write(dirs.dir_b, "same", "x")
        _write(dirs.dir_a, "changed", "old")
        _write(dirs.dir_b, "changed", "new")
        _write(dirs.dir_a, "left-only", "v")
        _write(dirs.dir_b, "right-only", "v")

        assert diff._compare(dirs.dir_a, dirs.dir_b, set()) == 1

        assert capsys.readouterr().out == (
            f"MATCH (1):\n  same\n\nDIFFER (1):\n  changed\n\nOnly in {dirs.dir_a} (1):\n  left-only\n\nOnly in {dirs.dir_b} (1):\n  right-only\n\nMISMATCH\n"
        )

    def test_identical_directories_report_identical(self, dirs, capsys):
        _write(dirs.dir_a, "key", "x")
        _write(dirs.dir_b, "key", "x")

        assert diff._compare(dirs.dir_a, dirs.dir_b, set()) == 0

        assert capsys.readouterr().out == "MATCH (1):\n  key\n\nIDENTICAL\n"

    def test_ignored_keys_are_reported_apart_with_their_own_state(self, dirs, capsys):
        for name, a, b in [("rotated", "old", "new"), ("untouched", "x", "x"), ("kept", "y", "y")]:
            _write(dirs.dir_a, name, a)
            _write(dirs.dir_b, name, b)
        _write(dirs.dir_a, "gone", "v")

        assert diff._compare(dirs.dir_a, dirs.dir_b, {"rotated", "untouched", "gone", "absent"}) == 0

        assert capsys.readouterr().out == (
            "MATCH (1):\n  kept\n\nIgnored (3):\n  gone (missing from one side)\n  rotated (differ)\n  untouched (match)\n\nIDENTICAL\n"
        )

    def test_a_directory_is_not_read_as_a_key(self, dirs, capsys):
        (dirs.dir_a / "subdir").mkdir()

        assert diff._compare(dirs.dir_a, dirs.dir_b, set()) == 0

        assert "subdir" not in capsys.readouterr().out


class TestMain:
    def test_it_compares_the_two_directories_it_is_given_and_ignores_the_named_keys(self, dirs, monkeypatch, capsys):
        _write(dirs.dir_a, "rotated", "old")
        _write(dirs.dir_b, "rotated", "new")
        _write(dirs.dir_a, "other", "old")
        _write(dirs.dir_b, "other", "new")
        monkeypatch.setattr(sys, "argv", ["diff", str(dirs.dir_a), str(dirs.dir_b), "--ignore", "rotated"])

        assert diff.main() == 1

        out = capsys.readouterr().out
        assert "DIFFER (1):\n  other\n" in out
        assert "rotated (differ)" in out

    def test_ignore_takes_several_keys(self, dirs, monkeypatch):
        for name in ("one", "two"):
            _write(dirs.dir_a, name, "old")
            _write(dirs.dir_b, name, "new")
        monkeypatch.setattr(sys, "argv", ["diff", str(dirs.dir_a), str(dirs.dir_b), "--ignore", "one", "two"])

        assert diff.main() == 0

    def test_a_missing_first_directory_is_a_usage_error_that_names_it(self, dirs, monkeypatch, capsys):
        monkeypatch.setattr(sys, "argv", ["diff", str(dirs.tmp / "nope"), str(dirs.dir_b)])

        assert diff.main() == 2

        assert capsys.readouterr().err == f"Not a directory: {dirs.tmp / 'nope'}\n"
