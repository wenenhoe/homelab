"""The session's apt proxy: what it leaves running and redirected, and that a proxy that is not answering leaves no redirect behind."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from unittest.mock import create_autospec

import pytest
from cloud_session import apt_proxy

CHAIN_RULE = tuple[str, ...]


@dataclass
class FakeHost:
    """The Docker daemon and the nat table of the session's machine, as far as the proxy uses them."""

    docker_up: bool = True
    pull_fails: bool = False
    iptables_refuses: str | None = None
    container: dict[str, object] | None = None
    chain: list[CHAIN_RULE] | None = None
    prerouting: list[CHAIN_RULE] = field(default_factory=list)

    def __call__(self, *command: str) -> subprocess.CompletedProcess[str]:
        program, *arguments = command
        outcome = self._docker(arguments) if program == "docker" else self._iptables(arguments)
        return subprocess.CompletedProcess(command, outcome[0], stdout=outcome[1], stderr=outcome[2])

    def _docker(self, arguments: list[str]) -> tuple[int, str, str]:
        verb = arguments[0]
        if verb == "info":
            return (0 if self.docker_up else 1), "", ""
        if verb == "inspect":
            return (1, "", "no such container") if self.container is None else (0, "true\n" if self.container["running"] else "false\n", "")
        if verb == "start":
            assert self.container is not None
            self.container["running"] = True
            return 0, "", ""
        if verb == "run":
            if self.pull_fails:
                return 1, "", "429 Too Many Requests"
            mounts = [arguments[i + 1] for i, word in enumerate(arguments) if word == "--volume"]
            self.container = {"running": True, "image": arguments[-1], "mounts": mounts, "network": arguments[arguments.index("--network") + 1]}
            return 0, "abc\n", ""
        if verb == "rm":
            self.container = None
            return 0, "", ""
        raise AssertionError(f"unexpected docker {arguments}")

    def _iptables(self, arguments: list[str]) -> tuple[int, str, str]:
        assert arguments[:2] == ["-t", "nat"]
        verb, *rest = arguments[2:]
        if self.iptables_refuses == verb:
            return 1, "", "iptables: Permission denied"
        if verb == "-N":
            if self.chain is not None:
                return 1, "", "Chain already exists"
            self.chain = []
        elif verb == "-F":
            self.chain = [] if self.chain is not None else None
        elif verb == "-X":
            self.chain = None
        elif verb == "-A":
            assert rest[0] == apt_proxy.CHAIN and self.chain is not None
            self.chain.append(tuple(rest[1:]))
        elif verb == "-C":
            return (0 if tuple(rest[1:]) in self.prerouting else 1), "", ""
        elif verb == "-I":
            self.prerouting.insert(0, tuple(rest[1:]))
        elif verb == "-D":
            self.prerouting.remove(tuple(rest[1:]))
        else:
            raise AssertionError(f"unexpected iptables {arguments}")
        return 0, "", ""


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> FakeHost:
    fake = FakeHost()
    monkeypatch.setattr(apt_proxy, "_run", create_autospec(apt_proxy._run, side_effect=fake))
    monkeypatch.setattr(apt_proxy, "listening", create_autospec(apt_proxy.listening, return_value=True))
    monkeypatch.setattr(apt_proxy.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(apt_proxy, "READY_SECONDS", -1)
    return fake


def jumps() -> list[CHAIN_RULE]:
    return [tuple(apt_proxy._jump(source)[1:]) for source in apt_proxy.SOURCES]


def test_a_fresh_session_gets_the_container_and_the_redirect(host: FakeHost) -> None:
    assert apt_proxy.start() == f"{apt_proxy.CONTAINER} created; apt traffic from the containers goes through it"

    assert host.container == {
        "running": True,
        "image": apt_proxy.SQUID_IMAGE,
        "mounts": [f"{apt_proxy.CONFIG}:/etc/squid/squid.conf:ro", f"{apt_proxy.VOLUME}:/var/spool/squid"],
        "network": "host",
    }
    assert sorted(host.prerouting) == sorted(jumps())


def test_the_redirect_leaves_private_destinations_alone_and_sends_the_rest_to_the_intercept_port(host: FakeHost) -> None:
    apt_proxy.start()

    assert host.chain == [("-d", network, "-j", "RETURN") for network in apt_proxy.PRIVATE] + [
        ("-p", "tcp", "--dport", "80", "-j", "REDIRECT", "--to-ports", str(apt_proxy.INTERCEPT_PORT))
    ]


def test_a_second_start_changes_nothing(host: FakeHost) -> None:
    apt_proxy.start()
    state = (dict(host.container or {}), list(host.chain or []), sorted(host.prerouting))

    assert apt_proxy.start() == f"{apt_proxy.CONTAINER} was already running; apt traffic from the containers goes through it"

    assert (host.container, host.chain, sorted(host.prerouting)) == state


def test_a_stopped_container_is_started_not_created_again(host: FakeHost) -> None:
    host.container = {"running": False, "image": "kept"}

    assert apt_proxy.start() == f"{apt_proxy.CONTAINER} started; apt traffic from the containers goes through it"

    assert host.container == {"running": True, "image": "kept"}


def test_a_proxy_that_does_not_answer_leaves_no_redirect_even_one_an_earlier_start_made(host: FakeHost) -> None:
    apt_proxy.start()
    apt_proxy.listening.return_value = False

    with pytest.raises(RuntimeError, match=f"{apt_proxy.CONTAINER} does not answer on port {apt_proxy.PROBE_PORT}"):
        apt_proxy.start()

    assert (host.prerouting, host.chain) == ([], None)


def test_a_container_that_cannot_be_created_leaves_no_redirect(host: FakeHost) -> None:
    host.prerouting = jumps()
    host.chain = [("left", "behind")]
    host.pull_fails = True

    with pytest.raises(RuntimeError, match="could not start apt-proxy: 429 Too Many Requests"):
        apt_proxy.start()

    assert (host.container, host.prerouting, host.chain) == (None, [], None)


@pytest.mark.parametrize("verb", [pytest.param("-A", id="the-redirect-rule"), pytest.param("-I", id="the-jump")])
def test_an_iptables_that_refuses_is_reported_and_leaves_no_redirect(host: FakeHost, verb: str) -> None:
    host.iptables_refuses = verb

    with pytest.raises(RuntimeError, match="iptables refused"):
        apt_proxy.start()

    assert host.prerouting == []


def test_without_a_docker_daemon_nothing_is_started_or_redirected(host: FakeHost) -> None:
    host.docker_up = False

    assert apt_proxy.start() == "no Docker daemon answers: the apt proxy was not started"

    assert (host.container, host.chain, host.prerouting) == (None, None, [])


def test_off_removes_the_container_and_the_redirect(host: FakeHost) -> None:
    apt_proxy.start()

    assert apt_proxy.stop().startswith(f"{apt_proxy.CONTAINER} removed")

    assert (host.container, host.chain, host.prerouting) == (None, None, [])


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        pytest.param([], 0, id="start"),
        pytest.param(["off"], 0, id="off"),
        pytest.param(["on"], 2, id="unknown-word"),
        pytest.param(["off", "now"], 2, id="too-many-words"),
    ],
)
def test_the_command_line_takes_nothing_or_off(host: FakeHost, arguments: list[str], code: int) -> None:
    assert apt_proxy.main(arguments) == code


def test_a_failure_of_the_command_line_is_reported_and_exits_non_zero(host: FakeHost, capsys: pytest.CaptureFixture[str]) -> None:
    host.pull_fails = True

    assert apt_proxy.main([]) == 1

    assert "FAILED: could not start apt-proxy" in capsys.readouterr().err


class TestSquidConfig:
    @pytest.fixture
    def config(self) -> str:
        return apt_proxy.CONFIG.read_text()

    def test_it_listens_where_the_redirect_and_the_probe_expect(self, config: str) -> None:
        assert f"http_port {apt_proxy.INTERCEPT_PORT} intercept" in config.splitlines()
        assert f"http_port {apt_proxy.PROBE_PORT}" in config.splitlines()

    def test_only_the_ubuntu_archive_is_stored_and_everything_else_passes_through(self, config: str) -> None:
        lines = config.splitlines()
        hosts = next(line for line in lines if line.startswith("acl apt_hosts dstdomain")).split()[3:]

        assert {"archive.ubuntu.com", "security.ubuntu.com"} <= set(hosts)
        assert lines.index("cache allow apt_hosts") < lines.index("cache deny all")
        assert "http_access allow localnet" in lines

    def test_the_cache_stays_within_the_sessions_disk_allowance(self, config: str) -> None:
        size = int(re.search(r"^cache_dir ufs /var/spool/squid (\d+) ", config, re.MULTILINE).group(1))

        assert size <= 4000

    def test_the_lists_are_always_revalidated_and_the_package_files_are_kept(self, config: str) -> None:
        lines = config.splitlines()

        assert any(line.startswith(r"refresh_pattern -i /dists/ 0 0% 0") for line in lines)
        assert any(line.startswith(r"refresh_pattern -i \.deb$ 129600") for line in lines)


def test_the_image_is_pinned_by_digest() -> None:
    assert re.fullmatch(r"ubuntu/squid:[\w.-]+@sha256:[0-9a-f]{64}", apt_proxy.SQUID_IMAGE)
