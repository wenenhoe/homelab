"""Unit tests for create_leaf_keys.main: which provider functions an argument runs, what a failure prints, and the exit status.

The create and rotate functions themselves are tested in tests/cloud_credentials/leaf_keys/.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest
from _responses import response
from b2sdk.v2.exception import B2Error
from cloud_credentials import create_leaf_keys
from requests import HTTPError


@pytest.fixture
def provider_calls(monkeypatch) -> list[tuple[str, tuple]]:
    """Replaces every create_* and rotate_* the module imported with a double that records its call and succeeds."""
    calls: list[tuple[str, tuple]] = []
    for name in ("create_r2", "create_b2", "create_oci", "rotate_r2", "rotate_b2", "rotate_oci"):
        real = getattr(create_leaf_keys, name)
        monkeypatch.setattr(create_leaf_keys, name, create_autospec(real, side_effect=lambda *args, name=name: calls.append((name, args)) or True))
    return calls


def run(monkeypatch, *argv: str) -> int:
    monkeypatch.setattr("sys.argv", ["create_leaf_keys", *argv])
    return create_leaf_keys.main()


class TestCreate:
    def test_without_arguments_every_provider_is_created(self, provider_calls, monkeypatch):
        assert run(monkeypatch) == 0

        assert [name for name, _ in provider_calls] == ["create_r2", "create_b2", "create_oci"]

    @pytest.mark.parametrize("provider", ["r2", "b2", "oci"])
    def test_one_provider_creates_only_that_one(self, provider_calls, monkeypatch, provider):
        assert run(monkeypatch, "--provider", provider) == 0

        assert [name for name, _ in provider_calls] == [f"create_{provider}"]

    def test_a_failing_provider_stops_the_run_and_names_the_status_and_body(self, provider_calls, monkeypatch, capsys):
        create_leaf_keys.create_r2.side_effect = HTTPError("403", response=response(403, text="token expired"))

        assert run(monkeypatch) == 1

        assert capsys.readouterr().err == "r2: request failed: 403 token expired\n"
        assert [name for name, _ in provider_calls] == []

    def test_an_sdk_error_is_reported_by_its_own_message(self, provider_calls, monkeypatch, capsys):
        create_leaf_keys.create_b2.side_effect = B2Error("bucket missing")

        assert run(monkeypatch, "--provider", "b2") == 1

        assert "b2: request failed: " in capsys.readouterr().err

    def test_providers_before_the_failing_one_have_run_and_those_after_have_not(self, provider_calls, monkeypatch):
        create_leaf_keys.create_b2.side_effect = B2Error("boom")

        assert run(monkeypatch) == 1

        assert [name for name, _ in provider_calls] == ["create_r2"]


class TestRotate:
    @pytest.mark.parametrize(
        ("leaf", "expected"),
        [("write", ["write"]), ("read", ["read"]), ("both", ["write", "read"])],
        ids=["write", "read", "both"],
    )
    def test_the_named_leaves_are_rotated_for_the_one_provider(self, provider_calls, monkeypatch, leaf, expected):
        assert run(monkeypatch, "--provider", "b2", "--rotate", leaf) == 0

        assert provider_calls == [("rotate_b2", (expected,))]

    @pytest.mark.parametrize("provider", ["r2", "b2", "oci"])
    def test_each_provider_dispatches_to_its_own_rotation(self, provider_calls, monkeypatch, provider):
        run(monkeypatch, "--provider", provider, "--rotate", "write")

        assert [name for name, _ in provider_calls] == [f"rotate_{provider}"]

    def test_a_rotation_that_reports_failure_exits_one(self, provider_calls, monkeypatch):
        create_leaf_keys.rotate_oci.side_effect = lambda leaves: False

        assert run(monkeypatch, "--provider", "oci", "--rotate", "read") == 1

    def test_rotating_every_provider_at_once_is_a_usage_error(self, provider_calls, monkeypatch, capsys):
        with pytest.raises(SystemExit) as raised:
            run(monkeypatch, "--rotate", "write")

        assert raised.value.code == 2
        assert "--rotate requires --provider r2, b2, or oci" in capsys.readouterr().err
        assert provider_calls == []

    def test_a_provider_error_during_rotation_names_the_provider_and_exits_one(self, provider_calls, monkeypatch, capsys):
        create_leaf_keys.rotate_r2.side_effect = HTTPError("500", response=response(500, text="upstream down"))

        assert run(monkeypatch, "--provider", "r2", "--rotate", "both") == 1

        assert capsys.readouterr().err == "r2: request failed: 500 upstream down\n"
