"""Unit tests for main() of the three scripts that mint a provider key for something other than cloud_sync: which provider functions an
argument runs, what a failure prints, and the exit status. The minting and rotation themselves are tested in each script's own file.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest
from _responses import response
from b2sdk.v2.exception import B2Error
from cloud_credentials import create_snapshot_readonly_keys, create_snapshot_write_keys, create_state_keys
from requests import HTTPError

SCRIPTS = [
    pytest.param(create_snapshot_readonly_keys, False, id="snapshot-readonly"),
    pytest.param(create_snapshot_write_keys, True, id="snapshot-write"),
    pytest.param(create_state_keys, True, id="state"),
]


def install(monkeypatch, module, names: tuple[str, ...]) -> list[tuple]:
    """Replaces each named function of the module with a recording double that succeeds."""
    calls: list[tuple] = []
    for name in names:
        real = getattr(module, name)
        monkeypatch.setattr(module, name, create_autospec(real, side_effect=lambda *args, name=name, **kwargs: calls.append((name, args, kwargs)) or True))
    return calls


def run(monkeypatch, module, *argv: str) -> int:
    monkeypatch.setattr("sys.argv", ["script", *argv])
    return module.main()


@pytest.mark.parametrize(("module", "can_rotate"), SCRIPTS)
class TestMint:
    def test_without_arguments_both_providers_are_minted_r2_first(self, monkeypatch, module, can_rotate):
        calls = install(monkeypatch, module, ("mint_r2", "mint_b2"))

        assert run(monkeypatch, module) == 0

        assert [name for name, _, _ in calls] == ["mint_r2", "mint_b2"]

    @pytest.mark.parametrize("provider", ["r2", "b2"])
    def test_one_provider_mints_only_that_one(self, monkeypatch, module, can_rotate, provider):
        calls = install(monkeypatch, module, ("mint_r2", "mint_b2"))

        assert run(monkeypatch, module, "--provider", provider) == 0

        assert [name for name, _, _ in calls] == [f"mint_{provider}"]

    def test_a_provider_that_reports_failure_makes_the_exit_status_one_but_the_other_still_runs(self, monkeypatch, module, can_rotate):
        calls = install(monkeypatch, module, ("mint_r2", "mint_b2"))
        module.mint_r2.side_effect = lambda *args, **kwargs: calls.append(("mint_r2", args, kwargs)) or False

        assert run(monkeypatch, module) == 1

        assert [name for name, _, _ in calls] == ["mint_r2", "mint_b2"]

    def test_an_http_error_is_reported_with_status_and_body_and_the_other_provider_still_runs(self, monkeypatch, module, can_rotate, capsys):
        calls = install(monkeypatch, module, ("mint_r2", "mint_b2"))
        module.mint_r2.side_effect = HTTPError("403", response=response(403, text="token expired"))

        assert run(monkeypatch, module) == 1

        assert capsys.readouterr().err == "r2: request failed: 403 token expired\n"
        assert [name for name, _, _ in calls] == ["mint_b2"]

    def test_a_b2_error_is_reported_by_its_message(self, monkeypatch, module, can_rotate, capsys):
        install(monkeypatch, module, ("mint_r2", "mint_b2"))
        module.mint_b2.side_effect = B2Error("bucket missing")

        assert run(monkeypatch, module, "--provider", "b2") == 1

        assert capsys.readouterr().err.startswith("b2: request failed: ")

    def test_an_unknown_provider_is_a_usage_error(self, monkeypatch, module, can_rotate, capsys):
        calls = install(monkeypatch, module, ("mint_r2", "mint_b2"))

        with pytest.raises(SystemExit) as raised:
            run(monkeypatch, module, "--provider", "gcp")

        assert raised.value.code == 2
        assert calls == []


class TestRotateSnapshotWrite:
    module = create_snapshot_write_keys

    @pytest.mark.parametrize("provider", ["r2", "b2"])
    def test_rotation_runs_the_providers_rotation_and_not_its_mint(self, monkeypatch, provider):
        calls = install(monkeypatch, self.module, ("mint_r2", "mint_b2", "rotate_r2", "rotate_b2"))

        assert run(monkeypatch, self.module, "--provider", provider, "--rotate") == 0

        assert [name for name, _, _ in calls] == [f"rotate_{provider}"]

    def test_a_rotation_that_reports_failure_exits_one(self, monkeypatch):
        install(monkeypatch, self.module, ("rotate_b2",))
        self.module.rotate_b2.side_effect = lambda: False

        assert run(monkeypatch, self.module, "--provider", "b2", "--rotate") == 1

    def test_rotating_every_provider_at_once_is_a_usage_error(self, monkeypatch, capsys):
        calls = install(monkeypatch, self.module, ("rotate_r2", "rotate_b2"))

        with pytest.raises(SystemExit) as raised:
            run(monkeypatch, self.module, "--rotate")

        assert raised.value.code == 2
        assert "--rotate requires --provider r2 or b2" in capsys.readouterr().err
        assert calls == []

    @pytest.mark.parametrize(
        ("provider", "error", "expected"),
        [
            ("r2", HTTPError("500", response=response(500, text="upstream down")), "r2: request failed: 500 upstream down\n"),
            ("b2", B2Error("boom"), None),
        ],
        ids=["http", "b2"],
    )
    def test_a_provider_error_during_rotation_is_reported_and_exits_one(self, monkeypatch, capsys, provider, error, expected):
        install(monkeypatch, self.module, (f"rotate_{provider}",))
        getattr(self.module, f"rotate_{provider}").side_effect = error

        assert run(monkeypatch, self.module, "--provider", provider, "--rotate") == 1

        err = capsys.readouterr().err
        assert err == expected if expected else err.startswith("b2: request failed: ")


class TestStateKeys:
    module = create_state_keys

    def test_a_plain_run_mints_without_rotating(self, monkeypatch):
        calls = install(monkeypatch, self.module, ("mint_r2",))

        run(monkeypatch, self.module, "--provider", "r2")

        assert calls == [("mint_r2", (), {"rotate": False})]

    def test_rotate_is_passed_to_the_one_provider(self, monkeypatch):
        calls = install(monkeypatch, self.module, ("mint_b2",))

        run(monkeypatch, self.module, "--provider", "b2", "--rotate")

        assert calls == [("mint_b2", (), {"rotate": True})]

    def test_rotating_every_provider_at_once_is_a_usage_error(self, monkeypatch, capsys):
        calls = install(monkeypatch, self.module, ("mint_r2", "mint_b2"))

        with pytest.raises(SystemExit) as raised:
            run(monkeypatch, self.module, "--rotate")

        assert raised.value.code == 2
        assert "--rotate requires --provider r2 or b2" in capsys.readouterr().err
        assert calls == []
