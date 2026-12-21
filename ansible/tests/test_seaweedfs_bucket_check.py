"""The lifecycle check of `seaweedfs_bucket` (`files/check.py`), run on bucket listings written out here.

`boto3` is not in the test environment, and the check only needs it to build a client, so a stand-in module is
registered before the script is loaded. The listings are what `list_object_versions` returns, one page each.

Run via `uv run pytest ansible/tests/ -v`.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[1] / "roles/seaweedfs_bucket/files/check.py"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
LIMITS = {"max_noncurrent_age_hours": 48, "max_lone_marker_age_hours": 96}


@pytest.fixture(scope="module")
def check():
    stand_ins = {
        "boto3": types.SimpleNamespace(client=lambda *args, **kwargs: None),
        "botocore": types.ModuleType("botocore"),
        "botocore.config": types.SimpleNamespace(Config=lambda **kwargs: None),
    }
    saved = {name: sys.modules.get(name) for name in stand_ins}
    sys.modules.update(stand_ins)
    try:
        spec = importlib.util.spec_from_file_location("seaweedfs_check", CHECK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for name, original in saved.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original
    return module


class _Paginator:
    def __init__(self, pages):
        self.pages = pages

    def paginate(self, Bucket):
        assert Bucket == "bucket"
        return iter(self.pages)


class _ClientError(Exception):
    pass


class _Client:
    exceptions = types.SimpleNamespace(ClientError=_ClientError)

    def __init__(self, *pages, retention=None):
        self.pages = pages
        self.retention = retention

    def get_object_retention(self, Bucket, Key, VersionId):
        assert Bucket == "bucket"
        if self.retention is None:
            raise _ClientError
        return {"Retention": {"Mode": "COMPLIANCE", "RetainUntilDate": self.retention}}

    def get_paginator(self, name):
        assert name == "list_object_versions"
        return _Paginator(self.pages)


def _ago(hours):
    return NOW - timedelta(hours=hours)


def _entry(key, version, hours_ago, latest):
    return {"Key": key, "VersionId": version, "LastModified": _ago(hours_ago), "IsLatest": latest}


def _outcome(check, capsys, *pages):
    client = _Client(*pages)
    entries = check.key_entries(client, "bucket")
    stuck = [item for item in check.noncurrent_ages(entries, NOW) if item[2] > LIMITS["max_noncurrent_age_hours"] * 3600]
    alone = [item for item in check.lone_marker_ages(entries, NOW) if item[2] > LIMITS["max_lone_marker_age_hours"] * 3600]
    return stuck, alone


def test_a_version_noncurrent_for_longer_than_the_limit_is_stuck_and_a_younger_one_is_not(check, capsys):
    page = {
        "Versions": [_entry("a", "v-old", 200, False), _entry("b", "v-young", 60, False)],
        "DeleteMarkers": [_entry("a", "m-a", 100, True), _entry("b", "m-b", 10, True)],
    }
    stuck, alone = _outcome(check, capsys, page)
    assert [(key, version) for key, version, _ in stuck] == [("a", "v-old")]
    assert alone == []


def test_a_marker_with_a_version_behind_it_is_not_alone_however_old(check, capsys):
    page = {"Versions": [_entry("a", "v1", 400, False)], "DeleteMarkers": [_entry("a", "m1", 300, True)]}
    _, alone = _outcome(check, capsys, page)
    assert alone == []


def test_a_marker_alone_is_reported_once_it_is_older_than_the_marker_limit_and_not_before(check, capsys):
    page = {"DeleteMarkers": [_entry("old", "m-old", 100, True), _entry("young", "m-young", 90, True)]}
    _, alone = _outcome(check, capsys, page)
    assert [(key, version) for key, version, _ in alone] == [("old", "m-old")]


def test_a_current_version_alone_is_neither(check, capsys):
    stuck, alone = _outcome(check, capsys, {"Versions": [_entry("a", "v1", 500, True)]})
    assert stuck == alone == []


def test_entries_of_one_key_on_different_pages_are_read_together(check, capsys):
    first = {"DeleteMarkers": [_entry("a", "m1", 500, True)]}
    second = {"Versions": [_entry("a", "v1", 600, False)]}
    stuck, alone = _outcome(check, capsys, first, second)
    assert [(key, version) for key, version, _ in stuck] == [("a", "v1")]
    assert alone == []


@pytest.mark.parametrize(
    ("page", "passes"),
    [
        ({"Versions": [_entry("a", "v1", 5, True)]}, True),
        ({"DeleteMarkers": [_entry("a", "m1", 200, True)]}, False),
        ({"Versions": [_entry("a", "v1", 300, False)], "DeleteMarkers": [_entry("a", "m1", 250, True)]}, False),
    ],
    ids=["a fresh archive", "a marker left alone", "a version the worker never removed"],
)
def test_the_check_passes_only_when_nothing_is_stuck(check, monkeypatch, capsys, page, passes):
    monkeypatch.setattr(check.boto3, "client", lambda *args, **kwargs: _Client(page))
    config = {"endpoint_url": "x", "access_key": "k", "secret_key": "s", "bucket": "bucket", **LIMITS}
    assert check.check_lifecycle(config, NOW) is passes
    out = capsys.readouterr().out
    assert f"noncurrent for more than {LIMITS['max_noncurrent_age_hours']} hours" in out
    assert f"older than {LIMITS['max_lone_marker_age_hours']} hours" in out


@pytest.mark.parametrize(
    ("retention", "said"),
    [
        (NOW + timedelta(hours=30), "locked until 2026-12-13 18:00 UTC"),
        (NOW - timedelta(hours=30), "lock ended 2026-12-11 06:00 UTC"),
        (None, "lock not readable"),
    ],
    ids=["still locked", "lock over", "no retention to read"],
)
def test_a_stuck_version_says_when_its_lock_ends(check, monkeypatch, capsys, retention, said):
    page = {"Versions": [_entry("a", "v1", 300, False)], "DeleteMarkers": [_entry("a", "m1", 250, True)]}
    monkeypatch.setattr(check.boto3, "client", lambda *args, **kwargs: _Client(page, retention=retention))
    config = {"endpoint_url": "x", "access_key": "k", "secret_key": "s", "bucket": "bucket", **LIMITS}
    assert check.check_lifecycle(config, NOW) is False
    assert f"a (v1) has been noncurrent for 250.0 hours, {said}" in capsys.readouterr().err
