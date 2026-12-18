"""`--ci-only`: the checks it keeps, the ones it drops, and what it refuses to combine with."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace

import pytest
from land_series import __main__ as cli
from land_series.land import Landed
from land_series.replay import Check


def parse(*flags: str):
    return cli.build_parser().parse_args(["--repo", ".", *flags])


def test_ci_only_runs_the_project_scope_check_in_the_land_group_and_nothing_else_and_remembers_nothing() -> None:
    checks, tip_checks, passed = cli.replay_plan(parse("--ci-only"))

    assert [check.argv[:5] for check in checks] == [("uv", "run", "--only-group", "land", "python")]
    assert "doc_scripts.check_project_scope" in checks[0].argv
    assert tip_checks == []
    assert passed is None


def test_without_the_flag_the_default_checks_still_run() -> None:
    checks, tip_checks, passed = cli.replay_plan(parse())

    assert len(checks) == 2
    assert tip_checks
    assert passed is not None


def test_ci_only_lands_with_no_pre_push_check(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Sequence[Check]] = []

    def land(*_args: object, push_checks: Sequence[Check], **_kwargs: object) -> list[Landed]:
        seen.append(push_checks)
        return []

    monkeypatch.setattr(cli, "land", land)

    surface = SimpleNamespace(console=SimpleNamespace(say=print), display=None)
    cli.land_rebuilding(parse("--ci-only", "--land"), [], surface)  # type: ignore[arg-type]
    cli.land_rebuilding(parse("--land"), [], surface)  # type: ignore[arg-type]

    assert seen[0] == []
    assert seen[1] == cli.default_push_checks()


def test_ci_only_is_not_taken_with_check(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--ci-only", "--check", "true", "--repo", str(tmp_path)])

    assert "--ci-only names the checks it runs" in capsys.readouterr().err
