"""The cloud session's preparation: what it changes on the session's machine, and that it does nothing elsewhere."""

from __future__ import annotations

import dataclasses
import json
import subprocess
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from cloud_session import prepare

REPO_ROOT = Path(__file__).resolve().parents[3]
MACHINE = prepare.Machine


@pytest.fixture(autouse=True)
def _no_real_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """A default `Machine()` names the real wrapper, daemon config, hosts file and checkout, so a test that builds one would change the host."""

    def refuse(*args: object, **kwargs: object) -> prepare.Machine:
        raise AssertionError("a test builds its own Machine under tmp_path; the default one is the real host")

    monkeypatch.setattr(prepare, "Machine", refuse)


@pytest.fixture(autouse=True)
def _no_real_apt_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The apt proxy starts a container and changes the host's nat table, which a test of the preparation must not do."""
    monkeypatch.setattr(prepare.apt_proxy, "start", create_autospec(prepare.apt_proxy.start, return_value="apt proxy stubbed"))


@pytest.fixture
def machine(tmp_path: Path) -> prepare.Machine:
    (tmp_path / "bundle.crt").write_text("bundle\n")
    (tmp_path / "hosts").write_text("127.0.0.1 localhost\n")
    (tmp_path / "cgroup").mkdir()
    return MACHINE(
        ca_bundle=tmp_path / "bundle.crt",
        daemon_json=tmp_path / "docker/daemon.json",
        wrapper=tmp_path / "runc-ca",
        hosts=tmp_path / "hosts",
        cgroup=tmp_path / "cgroup",
        pid_file=tmp_path / "docker.pid",
        containerd_dir=tmp_path / "containerd",
        docker_socket=tmp_path / "docker.sock",
        processes=tmp_path / "proc",
        log=tmp_path / "dockerd.log",
        repo=tmp_path / "no-checkout",
    )


@pytest.mark.parametrize("remote", [pytest.param({}, id="unset"), pytest.param({"CLAUDE_CODE_REMOTE": "false"}, id="false")])
def test_outside_a_cloud_session_nothing_is_touched(machine: prepare.Machine, remote: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    before = machine.hosts.read_text()

    assert prepare.main(remote, machine) == 0

    assert (machine.hosts.read_text(), machine.wrapper.exists(), capsys.readouterr().out) == (before, False, "")


MIRROR = {"registry-mirrors": ["https://mirror.gcr.io"]}


def test_a_machine_with_no_daemon_config_gets_one_naming_the_mirror(machine: prepare.Machine) -> None:
    assert prepare.write_daemon_config(machine) == "registry mirror configured"
    assert json.loads(machine.daemon_json.read_text()) == MIRROR


def test_a_daemon_config_the_machine_has_gets_the_mirror_and_keeps_its_other_settings(machine: prepare.Machine) -> None:
    machine.daemon_json.parent.mkdir(parents=True)
    machine.daemon_json.write_text('{"storage-driver": "fuse-overlayfs"}')

    report = prepare.write_daemon_config(machine)
    prepare.write_daemon_config(machine)

    assert (report, json.loads(machine.daemon_json.read_text())) == (
        f"registry mirror added to {machine.daemon_json}",
        {"storage-driver": "fuse-overlayfs", **MIRROR},
    )


@pytest.mark.parametrize(
    ("content", "said"),
    [
        pytest.param('{"registry-mirrors": ["https://own.example"]}', "names registry mirrors and was left alone", id="names mirrors"),
        pytest.param("not json", "is not a JSON object and was left alone", id="not json"),
        pytest.param('["x"]', "is not a JSON object and was left alone", id="not an object"),
    ],
)
def test_a_daemon_config_that_names_mirrors_or_cannot_take_one_is_left_as_it_is(machine: prepare.Machine, content: str, said: str) -> None:
    machine.daemon_json.parent.mkdir(parents=True)
    machine.daemon_json.write_text(content)

    assert prepare.write_daemon_config(machine) == f"{machine.daemon_json} {said}"
    assert machine.daemon_json.read_text() == content


def test_the_daemon_config_creates_the_directories_above_it(machine: prepare.Machine, tmp_path: Path) -> None:
    nested = dataclasses.replace(machine, daemon_json=tmp_path / "etc" / "docker" / "daemon.json")

    assert prepare.write_daemon_config(nested) == "registry mirror configured"
    assert nested.daemon_json.exists()


def test_the_wrapper_is_installed_only_where_there_is_a_bundle_to_read(machine: prepare.Machine) -> None:
    assert prepare.install_wrapper(machine) is True
    assert machine.wrapper.read_text() == prepare.WRAPPER_SOURCE.read_text()
    assert machine.wrapper.stat().st_mode & 0o777 == 0o755

    machine.wrapper.unlink()
    machine.ca_bundle.unlink()
    assert prepare.install_wrapper(machine) is False
    assert not machine.wrapper.exists()


def test_every_scenario_name_in_the_tree_is_added_once(machine: prepare.Machine) -> None:
    names = prepare.scenario_names(REPO_ROOT)

    prepare.add_hosts(machine, names)
    prepare.add_hosts(machine, names)

    assert {"vault-backed.localtest.me", "openbao.vault-backed.localtest.me"} <= set(names)
    assert machine.hosts.read_text() == f"127.0.0.1 localhost\n127.0.0.1 {' '.join(names)}\n"


@pytest.mark.parametrize("before", [pytest.param({}, id="no proxy exceptions"), pytest.param({"NO_PROXY": "a.example"}, id="some already")])
def test_the_test_domain_is_added_to_the_proxy_exceptions_of_later_commands(tmp_path: Path, before: dict[str, str]) -> None:
    env_file = tmp_path / "env"
    prepare.bypass_proxy(str(env_file))
    prepare.bypass_proxy(str(env_file))

    shown = subprocess.run(["bash", "-c", f'. {env_file}; echo "$NO_PROXY"'], env=before, capture_output=True, text=True, check=True).stdout

    assert shown.strip() == ",".join([*before.values(), ".localtest.me"])
    assert len(env_file.read_text().splitlines()) == 2


@pytest.mark.parametrize(
    ("controllers", "wrapped", "starts"),
    [
        pytest.param(False, True, ["unshare", "dockerd", "--default-runtime"], id="cgroup v1, wrapped"),
        pytest.param(True, True, ["dockerd", "--default-runtime"], id="cgroup v2, wrapped"),
        pytest.param(True, False, ["dockerd"], id="cgroup v2, no bundle"),
    ],
)
def test_the_daemon_gets_cgroup2_and_the_wrapper_only_where_needed(machine: prepare.Machine, controllers: bool, wrapped: bool, starts: list[str]) -> None:
    if controllers:
        (machine.cgroup / "cgroup.controllers").write_text("cpu\n")

    command = prepare.daemon_command(machine, wrapped)

    assert [word for word in command if word in {"unshare", "dockerd", "--default-runtime"}] == starts
    assert command[0] == starts[0]


@pytest.mark.parametrize(("owner", "kept"), [pytest.param("dockerd", True, id="a running daemon"), pytest.param("bash", False, id="another process")])
def test_a_pid_file_that_names_no_daemon_is_removed(machine: prepare.Machine, owner: str, kept: bool) -> None:
    machine.pid_file.write_text("41\n")
    (machine.processes / "41").mkdir(parents=True)
    (machine.processes / "41/comm").write_text(f"{owner}\n")

    said = prepare.clear_stale_pid_file(machine)

    assert machine.pid_file.exists() is kept
    assert said == (None if kept else "removed a stale dockerd pid 41")


def start_process(machine: prepare.Machine, pid: str, name: str) -> None:
    (machine.processes / pid).mkdir(parents=True)
    (machine.processes / pid / "comm").write_text(f"{name}\n")


@pytest.fixture
def containerd(machine: prepare.Machine) -> prepare.Machine:
    """What a restored session keeps of containerd and dockerd: the pid file and the sockets, as `/run` holds them."""
    machine.processes.mkdir()
    machine.containerd_dir.mkdir()
    (machine.containerd_dir / "containerd.pid").write_text("226")
    for name in ("containerd.sock", "containerd.sock.ttrpc", "containerd-debug.sock", "containerd.toml"):
        (machine.containerd_dir / name).write_text("")
    machine.docker_socket.write_text("")
    return machine


def test_a_containerd_pid_that_names_no_process_is_removed_with_the_sockets(containerd: prepare.Machine) -> None:
    said = prepare.clear_stale_containerd(containerd)

    assert said == "removed a stale containerd pid 226"
    assert not (containerd.containerd_dir / "containerd.pid").exists()
    assert not list(containerd.containerd_dir.glob("containerd*.sock*"))
    assert not containerd.docker_socket.exists()
    assert (containerd.containerd_dir / "containerd.toml").exists()


def test_a_containerd_pid_taken_by_another_process_is_stale(containerd: prepare.Machine) -> None:
    start_process(containerd, "226", "bash")

    assert prepare.clear_stale_containerd(containerd) == "removed a stale containerd pid 226"
    assert not (containerd.containerd_dir / "containerd.pid").exists()


def test_a_running_containerd_keeps_its_pid_file_and_sockets(containerd: prepare.Machine) -> None:
    start_process(containerd, "226", "containerd")

    assert prepare.clear_stale_containerd(containerd) is None
    assert (containerd.containerd_dir / "containerd.pid").read_text() == "226"
    assert (containerd.containerd_dir / "containerd.sock").exists()
    assert (containerd.containerd_dir / "containerd-debug.sock").exists()
    assert containerd.docker_socket.exists()


def test_the_docker_socket_of_a_running_dockerd_is_kept_when_containerd_is_stale(containerd: prepare.Machine) -> None:
    start_process(containerd, "300", "dockerd")

    assert prepare.clear_stale_containerd(containerd) == "removed a stale containerd pid 226"
    assert not (containerd.containerd_dir / "containerd.sock").exists()
    assert containerd.docker_socket.exists()


def test_a_machine_with_no_containerd_pid_file_is_left_as_it_is(machine: prepare.Machine) -> None:
    machine.docker_socket.write_text("")

    assert prepare.clear_stale_containerd(machine) is None
    assert machine.docker_socket.exists()


def test_a_daemon_already_running_with_the_wrapper_is_left_running(machine: prepare.Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prepare, "docker_info", create_autospec(prepare.docker_info, return_value="ca"))

    assert prepare.start_docker(machine, True) == "dockerd was already running"
    assert not machine.log.exists()


def test_a_daemon_running_without_the_wrapper_is_reported(machine: prepare.Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prepare, "docker_info", create_autospec(prepare.docker_info, return_value="runc"))

    with pytest.raises(RuntimeError, match="without the certificate wrapper"):
        prepare.start_docker(machine, True)


def test_a_failed_step_is_reported_and_the_others_still_run(
    machine: prepare.Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(prepare, "start_docker", create_autospec(prepare.start_docker, side_effect=RuntimeError("no daemon")))
    machine.hosts.unlink()

    assert prepare.main({"CLAUDE_CODE_REMOTE": "true"}, machine) == 0

    out = capsys.readouterr().out
    assert "FAILED to add the scenario names" in out
    assert "FAILED to start dockerd: no daemon" in out
    assert machine.daemon_json.exists()


def git(path: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "a",
        "GIT_AUTHOR_EMAIL": "a@example.invalid",
        "GIT_COMMITTER_NAME": "a",
        "GIT_COMMITTER_EMAIL": "a@example.invalid",
        "PATH": "/usr/bin:/bin",
    }
    return subprocess.run(["git", "-C", str(path), *args], env=env, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def checkout(machine: prepare.Machine, tmp_path: Path) -> prepare.Machine:
    """A clone on the branch `session`, which `origin` does not have, with a tracking ref `origin/session` as the environment leaves it."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    git(origin, "commit", "-q", "--allow-empty", "-m", "first")
    git(tmp_path, "clone", "-q", str(origin), "no-checkout")
    git(machine.repo, "switch", "-q", "-c", "session")
    git(machine.repo, "update-ref", "refs/remotes/origin/session", "HEAD")
    git(machine.repo, "commit", "-q", "--allow-empty", "-m", "work")
    return machine


def tracking_ref_exists(machine: prepare.Machine) -> bool:
    return (
        subprocess.run(
            ["git", "-C", str(machine.repo), "rev-parse", "-q", "--verify", "refs/remotes/origin/session"], capture_output=True, check=False
        ).returncode
        == 0
    )


def test_a_tracking_ref_of_a_branch_origin_lacks_is_dropped(checkout: prepare.Machine) -> None:
    said = prepare.drop_stale_tracking_ref(checkout)

    assert said.startswith("session has no branch on origin: its tracking ref was dropped")
    assert not tracking_ref_exists(checkout)
    assert git(checkout.repo, "log", "-1", "--format=%s") == "work"


def test_the_tracking_ref_of_a_branch_origin_has_is_kept(checkout: prepare.Machine) -> None:
    git(checkout.repo, "push", "-q", "origin", "session")

    assert prepare.drop_stale_tracking_ref(checkout) == "origin has session: its tracking ref was left alone"
    assert tracking_ref_exists(checkout)


def test_the_tracking_ref_is_kept_when_origin_cannot_be_asked(checkout: prepare.Machine, tmp_path: Path) -> None:
    git(checkout.repo, "remote", "set-url", "origin", str(tmp_path / "nowhere"))

    assert prepare.drop_stale_tracking_ref(checkout).startswith("origin could not be asked (")
    assert tracking_ref_exists(checkout)


def test_a_branch_with_no_tracking_ref_is_left_as_it_is(checkout: prepare.Machine) -> None:
    git(checkout.repo, "update-ref", "-d", "refs/remotes/origin/session")

    assert prepare.drop_stale_tracking_ref(checkout) == "session has no tracking ref"


def test_a_detached_head_has_no_tracking_ref_to_drop(checkout: prepare.Machine) -> None:
    git(checkout.repo, "switch", "-q", "--detach")

    assert prepare.drop_stale_tracking_ref(checkout) == "HEAD is detached: no tracking ref to drop"
    assert tracking_ref_exists(checkout)


def test_a_directory_that_is_no_checkout_is_left_alone(machine: prepare.Machine) -> None:
    assert prepare.drop_stale_tracking_ref(machine).endswith("is not a git checkout: no tracking ref to drop")


def test_the_preparation_drops_the_tracking_ref_with_the_other_steps(checkout: prepare.Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prepare, "start_docker", create_autospec(prepare.start_docker, return_value="dockerd started"))

    report = prepare.prepare(checkout, None)

    assert any("its tracking ref was dropped" in line for line in report)
    assert not tracking_ref_exists(checkout)


class TestStartDocker:
    """The daemon is started in its own session with its output in the log, and waited for until it answers."""

    @pytest.fixture
    def popen(self, monkeypatch: pytest.MonkeyPatch):
        fake = create_autospec(subprocess.Popen, instance=False)
        monkeypatch.setattr(prepare.subprocess, "Popen", fake)
        monkeypatch.setattr(prepare, "clear_stale_pid_file", create_autospec(prepare.clear_stale_pid_file, return_value=None))
        monkeypatch.setattr(prepare, "clear_stale_containerd", create_autospec(prepare.clear_stale_containerd, return_value=None))
        return fake

    def test_the_daemon_is_started_detached_with_its_output_in_the_log(self, machine: prepare.Machine, popen, monkeypatch: pytest.MonkeyPatch) -> None:
        popen.return_value.poll.return_value = None
        monkeypatch.setattr(prepare, "docker_info", create_autospec(prepare.docker_info, side_effect=[None, None, "ca"]))
        sleeps: list[float] = []
        monkeypatch.setattr(prepare.time, "sleep", sleeps.append)

        assert prepare.start_docker(machine, True) == "dockerd started"

        [call] = popen.call_args_list
        assert call.args == (prepare.daemon_command(machine, True),)
        assert call.kwargs["stdin"] == subprocess.DEVNULL
        assert call.kwargs["stderr"] == subprocess.STDOUT
        assert call.kwargs["start_new_session"] is True
        assert call.kwargs["stdout"].name == str(machine.log)
        assert sleeps == [1]

    def test_what_was_cleared_before_the_start_is_in_the_report_and_in_the_failure(
        self, machine: prepare.Machine, popen, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        prepare.clear_stale_containerd.return_value = "removed a stale containerd pid 226"
        popen.return_value.poll.return_value = None
        monkeypatch.setattr(prepare, "docker_info", create_autospec(prepare.docker_info, side_effect=[None, "ca"]))

        assert prepare.start_docker(machine, True) == "dockerd started; removed a stale containerd pid 226"

        popen.return_value.poll.return_value = 1
        prepare.docker_info.side_effect = None
        prepare.docker_info.return_value = None
        with pytest.raises(RuntimeError, match=r"did not start; see .*; removed a stale containerd pid 226"):
            prepare.start_docker(machine, True)

    def test_the_command_is_built_for_whether_the_wrapper_is_installed(self, machine: prepare.Machine, popen, monkeypatch: pytest.MonkeyPatch) -> None:
        popen.return_value.poll.return_value = None
        monkeypatch.setattr(prepare, "docker_info", create_autospec(prepare.docker_info, side_effect=[None, "runc"]))

        prepare.start_docker(machine, False)

        assert "--default-runtime" not in popen.call_args.args[0]

    def test_a_daemon_that_exits_before_it_answers_is_reported_with_the_log_path(
        self, machine: prepare.Machine, popen, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        popen.return_value.poll.return_value = 1
        monkeypatch.setattr(prepare, "docker_info", create_autospec(prepare.docker_info, return_value=None))

        with pytest.raises(RuntimeError, match=f"dockerd did not start; see {machine.log}"):
            prepare.start_docker(machine, True)

    def test_a_daemon_that_never_answers_is_given_up_on_when_the_time_is_up(self, machine: prepare.Machine, popen, monkeypatch: pytest.MonkeyPatch) -> None:
        popen.return_value.poll.return_value = None
        info = create_autospec(prepare.docker_info, return_value=None)
        monkeypatch.setattr(prepare, "docker_info", info)
        monkeypatch.setattr(prepare.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(prepare, "START_TIMEOUT_SECONDS", -1)

        with pytest.raises(RuntimeError, match="did not start"):
            prepare.start_docker(machine, True)

        assert info.call_count == 1


def test_the_report_says_whether_the_certificate_wrapper_was_installed(machine: prepare.Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prepare, "start_docker", create_autospec(prepare.start_docker, return_value="dockerd started"))

    installed = prepare.prepare(machine, None)
    machine.wrapper.unlink()
    machine.ca_bundle.unlink()
    missing = prepare.prepare(machine, None)

    assert installed[0] == "certificate wrapper installed"
    assert missing[0] == f"no {machine.ca_bundle}: containers run unwrapped"


def test_the_daemon_is_told_whether_the_wrapper_was_installed(machine: prepare.Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    start = create_autospec(prepare.start_docker, return_value="dockerd started")
    monkeypatch.setattr(prepare, "start_docker", start)
    machine.ca_bundle.unlink()

    prepare.prepare(machine, None)

    start.assert_called_once_with(machine, False)


def test_the_apt_proxy_is_started_after_the_daemon_and_its_failure_is_reported(machine: prepare.Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prepare, "start_docker", create_autospec(prepare.start_docker, return_value="dockerd started"))
    prepare.apt_proxy.start.side_effect = RuntimeError("no port")

    report = prepare.prepare(machine, None)

    assert report[-2:] == ["dockerd started", "FAILED to start the apt proxy: no port"]


@pytest.fixture
def shallow(machine: prepare.Machine, tmp_path: Path) -> prepare.Machine:
    """A depth-1 clone of an `origin` whose `main` has three commits, on a branch `session` of its own."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    for name in ("first", "second", "third"):
        git(origin, "commit", "-q", "--allow-empty", "-m", name)
    git(tmp_path, "clone", "-q", "--depth", "1", f"file://{origin}", "no-checkout")
    git(machine.repo, "switch", "-q", "-c", "session")
    return machine


def commit_count(machine: prepare.Machine) -> int:
    return int(git(machine.repo, "rev-list", "--count", "HEAD"))


def test_a_shallow_clone_gets_the_whole_history_of_main(shallow: prepare.Machine) -> None:
    assert commit_count(shallow) == 1

    assert prepare.deepen_history(shallow) == "the clone's whole history was fetched"

    assert (commit_count(shallow), git(shallow.repo, "rev-parse", "--is-shallow-repository")) == (3, "false")


def test_a_clone_with_its_whole_history_is_left_as_it_is(shallow: prepare.Machine) -> None:
    prepare.deepen_history(shallow)

    assert prepare.deepen_history(shallow) == "the clone has its whole history"


def test_a_failed_fetch_is_an_error_that_says_what_skips(shallow: prepare.Machine, tmp_path: Path) -> None:
    git(shallow.repo, "remote", "set-url", "origin", str(tmp_path / "nowhere"))

    with pytest.raises(RuntimeError, match=r"check-moved-files skips itself until `git fetch --unshallow origin main` works"):
        prepare.deepen_history(shallow)

    assert commit_count(shallow) == 1


def test_a_branch_fetched_shallow_from_elsewhere_gets_its_whole_history_too(shallow: prepare.Machine, tmp_path: Path) -> None:
    other = tmp_path / "origin"
    git(other, "switch", "-q", "--orphan", "trial")
    git(other, "commit", "-q", "--allow-empty", "-m", "trial base")
    git(other, "commit", "-q", "--allow-empty", "-m", "trial work")
    git(shallow.repo, "fetch", "-q", "--depth", "1", "origin", "trial")
    git(shallow.repo, "switch", "-q", "--detach", "FETCH_HEAD")

    prepare.deepen_history(shallow)

    assert (commit_count(shallow), git(shallow.repo, "rev-parse", "--is-shallow-repository")) == (2, "false")


def test_a_directory_that_is_no_checkout_gets_no_history(machine: prepare.Machine) -> None:
    assert prepare.deepen_history(machine).endswith("is not a git checkout: no history to fetch")


def test_the_preparation_deepens_the_history_with_the_other_steps(shallow: prepare.Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prepare, "start_docker", create_autospec(prepare.start_docker, return_value="dockerd started"))

    report = prepare.prepare(shallow, None)

    assert "the clone's whole history was fetched" in report
    assert commit_count(shallow) == 3
