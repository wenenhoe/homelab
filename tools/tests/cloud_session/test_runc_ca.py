"""The runc wrapper adds the environment's certificate authorities to a container, and writes nothing outside it."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from cloud_session import runc_ca


def pem(body: str) -> str:
    return f"-----BEGIN CERTIFICATE-----\n{body}\n-----END CERTIFICATE-----"


STANDARD, ADDED = pem("c3RhbmRhcmQ="), pem("YWRkZWQ=")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "rootfs"
    (root / "etc/ssl/certs").mkdir(parents=True)
    (root / "etc/ssl/certs/ca-certificates.crt").write_text(STANDARD + "\n")
    return root


def store(root: Path) -> list[str]:
    return runc_ca.certificates(root / "etc/ssl/certs/ca-certificates.crt")


def test_only_the_certificates_mozilla_lacks_are_added(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle.crt"
    bundle.write_text(f"{STANDARD}\n{ADDED}\n{ADDED}\n")
    (tmp_path / "mozilla").mkdir()
    (tmp_path / "mozilla/one.crt").write_text(STANDARD)

    assert runc_ca.added(bundle, str(tmp_path / "mozilla/*.crt")) == [ADDED]


def test_with_nothing_to_compare_against_no_container_is_changed(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no Mozilla certificates"):
        runc_ca.added(tmp_path / "bundle.crt", str(tmp_path / "mozilla/*.crt"))


def test_a_container_gets_the_certificate_in_its_store_and_as_a_local_one(root: Path) -> None:
    runc_ca.trust(root, [ADDED])
    runc_ca.trust(root, [ADDED])

    assert store(root) == [STANDARD, ADDED]
    assert (root / "usr/local/share/ca-certificates/session-egress-0.crt").read_text() == ADDED + "\n"


@pytest.mark.parametrize(
    "linked",
    [
        pytest.param("etc/ssl/certs/ca-certificates.crt", id="the store"),
        pytest.param("usr/local/share/ca-certificates", id="the local directory"),
        pytest.param("usr/local/share/ca-certificates/session-egress-0.crt", id="a local certificate"),
    ],
)
def test_a_link_in_the_image_sends_no_write_outside_it(root: Path, tmp_path: Path, linked: str) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file").write_text(STANDARD)
    path = root / linked
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    path.symlink_to(outside if linked.endswith("ca-certificates") else outside / "file")

    runc_ca.trust(root, [ADDED])

    assert [p.name for p in outside.iterdir()] == ["file"]
    assert (outside / "file").read_text() == STANDARD


@pytest.mark.parametrize(
    ("args", "creates"),
    [
        pytest.param(["--root", "/r", "create", "--bundle", "BUNDLE", "id"], True, id="create"),
        pytest.param(["--root", "/r", "start", "id"], False, id="start"),
    ],
)
def test_runc_is_handed_the_arguments_after_a_create_changes_its_container(root: Path, tmp_path: Path, args: list[str], creates: bool) -> None:
    (tmp_path / "config.json").write_text(json.dumps({"root": {"path": "rootfs"}}))
    args = [str(tmp_path) if arg == "BUNDLE" else arg for arg in args]
    with (
        patch.object(os, "execv", autospec=True) as execv,
        patch.object(runc_ca, "added", autospec=True, return_value=[ADDED]),
        patch.object(runc_ca, "mirrors", autospec=True, return_value=[]),
    ):
        runc_ca.main(args)

    execv.assert_called_once_with(runc_ca.RUNC, ["runc", *args])
    assert (ADDED in store(root)) is creates


MIRROR = "https://mirror.example"


@pytest.fixture
def instance(root: Path) -> Path:
    """A container filesystem that holds a dockerd, with the daemon.json an image of scenarios bakes in."""
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/bin/dockerd").write_text("")
    (root / "etc/docker").mkdir(parents=True)
    (root / "etc/docker/daemon.json").write_text('{"storage-driver": "fuse-overlayfs"}\n')
    return root


def daemon_json(root: Path) -> dict[str, object]:
    return json.loads((root / "etc/docker/daemon.json").read_text())


def test_a_dockerd_inside_a_container_is_given_the_mirrors_and_keeps_its_other_settings(instance: Path) -> None:
    runc_ca.mirror(instance, [MIRROR])
    runc_ca.mirror(instance, [MIRROR])

    assert daemon_json(instance) == {"storage-driver": "fuse-overlayfs", "registry-mirrors": [MIRROR]}


def test_a_dockerd_with_no_config_file_gets_one(instance: Path) -> None:
    (instance / "etc/docker/daemon.json").unlink()

    runc_ca.mirror(instance, [MIRROR])

    assert daemon_json(instance) == {"registry-mirrors": [MIRROR]}


def test_a_container_without_a_dockerd_is_left_alone(root: Path) -> None:
    runc_ca.mirror(root, [MIRROR])

    assert not (root / "etc/docker").exists()


def test_mirrors_a_config_already_names_are_kept(instance: Path) -> None:
    (instance / "etc/docker/daemon.json").write_text('{"registry-mirrors": ["https://own.example"]}')

    runc_ca.mirror(instance, [MIRROR])

    assert daemon_json(instance) == {"registry-mirrors": ["https://own.example"]}


@pytest.mark.parametrize("content", [pytest.param("not json", id="not json"), pytest.param("[1]", id="not an object")])
def test_a_config_that_is_not_a_json_object_is_left_as_it_is(instance: Path, content: str) -> None:
    (instance / "etc/docker/daemon.json").write_text(content)

    runc_ca.mirror(instance, [MIRROR])

    assert (instance / "etc/docker/daemon.json").read_text() == content


def test_with_no_mirrors_to_give_nothing_is_written(instance: Path) -> None:
    before = (instance / "etc/docker/daemon.json").read_text()

    runc_ca.mirror(instance, [])

    assert (instance / "etc/docker/daemon.json").read_text() == before


@pytest.mark.parametrize(
    "linked",
    [pytest.param("etc/docker/daemon.json", id="the config"), pytest.param("etc/docker", id="its directory")],
)
def test_a_link_in_the_image_sends_the_mirror_nowhere_outside_it(instance: Path, tmp_path: Path, linked: str) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "daemon.json").write_text("{}")
    path = instance / linked
    if path.is_dir():
        (path / "daemon.json").unlink()
        path.rmdir()
    else:
        path.unlink()
    path.symlink_to(outside if linked == "etc/docker" else outside / "daemon.json")

    runc_ca.mirror(instance, [MIRROR])

    assert (outside / "daemon.json").read_text() == "{}"


@pytest.mark.parametrize(
    ("content", "mirrors"),
    [
        pytest.param('{"registry-mirrors": ["https://mirror.example"]}', [MIRROR], id="named"),
        pytest.param("{}", [], id="none named"),
        pytest.param("not json", [], id="unreadable"),
        pytest.param('["x"]', [], id="not an object"),
        pytest.param('{"registry-mirrors": "https://mirror.example"}', [], id="not a list"),
    ],
)
def test_the_mirrors_are_those_the_sessions_own_daemon_names(tmp_path: Path, content: str, mirrors: list[str]) -> None:
    config = tmp_path / "daemon.json"
    config.write_text(content)

    assert runc_ca.mirrors(config) == mirrors


def test_no_config_on_the_machine_names_no_mirrors(tmp_path: Path) -> None:
    assert runc_ca.mirrors(tmp_path / "absent.json") == []


def test_a_create_gives_a_dockerd_inside_the_container_the_mirrors(instance: Path, tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text(json.dumps({"root": {"path": "rootfs"}}))
    args = ["create", "--bundle", str(tmp_path), "id"]
    with (
        patch.object(os, "execv", autospec=True),
        patch.object(runc_ca, "added", autospec=True, return_value=[]),
        patch.object(runc_ca, "mirrors", autospec=True, return_value=[MIRROR]),
    ):
        runc_ca.main(args)

    assert daemon_json(instance)["registry-mirrors"] == [MIRROR]


def test_the_wrapper_runs_by_itself_on_the_machines_python() -> None:
    source = Path(runc_ca.__file__).read_text()
    tree = ast.parse(source)

    assert source.startswith("#!/usr/bin/python3 -I\n")
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
