"""A series built with no plan file, and the defaults of `--repo`."""

from __future__ import annotations

from pathlib import Path

import pytest
from _delivery_repo import Workspace, git
from deliver_series.__main__ import main
from land_series.manifest import order_layers, parse_series

TITLE = "feat(gateway): declare the production gateway"


def build(workspace: Workspace, *extra: str) -> int:
    return main(["--repo", str(workspace.work), "--out", str(workspace.out), "--build-only", *extra])


def layers_written(workspace: Workspace):
    [written] = workspace.out.iterdir()
    return order_layers(parse_series(written.read_bytes(), written.name))


def test_with_no_plan_every_commit_is_one_layer_named_for_the_branch(workspace: Workspace) -> None:
    git(workspace.work, "switch", "-q", "-c", "gateway-vm")
    workspace.commit("feat(gateway): add the vm")

    assert build(workspace) == 0

    assert [(layer.id, layer.slug, layer.title) for layer in layers_written(workspace)] == [("0001a", "gateway-vm", None)]


def test_a_layer_of_several_commits_takes_the_title_given(workspace: Workspace) -> None:
    git(workspace.work, "switch", "-q", "-c", "gateway-vm")
    workspace.commit("feat(gateway): add the vm")
    workspace.commit("docs(gateway): describe it")

    assert build(workspace, "--title", TITLE) == 0

    assert [(layer.id, layer.slug, layer.title) for layer in layers_written(workspace)] == [("0001a", "gateway-vm", TITLE), ("0001b", "gateway-vm", TITLE)]


def test_several_commits_with_no_title_are_refused_and_the_flag_is_named(workspace: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    git(workspace.work, "switch", "-q", "-c", "gateway-vm")
    workspace.commit("feat(gateway): add the vm")
    workspace.commit("docs(gateway): describe it")

    assert build(workspace) == 1

    assert "give --title" in capsys.readouterr().err
    assert list(workspace.out.iterdir()) == []


def test_a_slug_flag_stands_in_for_a_branch_name_that_is_not_one(workspace: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    git(workspace.work, "switch", "-q", "-c", "claude/gateway-vm")
    workspace.commit("feat(gateway): add the vm")

    assert build(workspace) == 1
    assert "give one with --slug" in capsys.readouterr().err

    assert build(workspace, "--slug", "gateway-vm") == 0
    assert [layer.slug for layer in layers_written(workspace)] == ["gateway-vm"]


def test_the_main_branch_is_not_a_slug(workspace: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    workspace.commit("feat(gateway): add the vm")

    assert build(workspace) == 1
    assert "not a branch slug" in capsys.readouterr().err


def test_no_commits_above_the_base_are_refused_with_no_plan(workspace: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    assert build(workspace) == 1
    assert "no commits above the base" in capsys.readouterr().err


def test_a_plan_is_not_taken_with_the_flags_that_stand_in_for_it(workspace: Workspace, plan_file: Path) -> None:
    plan_file.write_text("gateway-vm 1\n")

    with pytest.raises(SystemExit):
        main([str(plan_file), "--slug", "other", "--repo", str(workspace.work)])


def test_the_checkout_is_the_one_the_current_directory_is_in(workspace: Workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    git(workspace.work, "switch", "-q", "-c", "gateway-vm")
    workspace.commit("feat(gateway): add the vm", files={"tools/gateway.txt": "x"})
    monkeypatch.chdir(workspace.work / "tools")

    assert main(["--out", str(workspace.out), "--build-only"]) == 0
