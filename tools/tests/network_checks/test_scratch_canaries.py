"""Tests for the namespace canaries a scratch gateway is checked with.

The first group runs anywhere. The second builds namespaces, a bridge and sshd daemons, and runs the real runner through
them against a stand-in gateway whose firewall the test changes: it needs root, `ip`, `nft`, `sshd` and `ssh-keygen`, and
is skipped where it has not got them (the CI runners run as an ordinary user).

Run via `uv run pytest tools/tests/ -v`; as root for the second group.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from network_checks import runner, scratch_canaries, scratch_plan
from network_checks.flow_list import load_flow_list
from stand_in_flows import FLOWS, VLANS

PACKAGE = Path(scratch_canaries.__file__).resolve()
BRIDGE = "opngbr"
GATEWAY_NS = "opng-gateway"


class TestHosts:
    def test_the_runner_comes_first_with_its_fixed_mac_and_each_zone_gets_a_distinct_one(self, flows_path):
        plan = scratch_plan.build_plan(load_flow_list(flows_path), VLANS)
        listed = scratch_canaries.hosts(plan)
        zone_macs = [scratch_canaries.macs(index, host["mac"])[1] for index, host in enumerate(listed)]

        assert [host["name"] for host in listed] == ["runner", *load_flow_list(flows_path).zones]
        assert zone_macs[0] == scratch_plan.RUNNER_MAC
        assert len(set(zone_macs)) == len(zone_macs)

    def test_a_zone_host_holds_its_canary_and_its_stand_ins(self, flows_path):
        plan = scratch_plan.build_plan(load_flow_list(flows_path), VLANS)

        assert {host["name"]: host["addresses"] for host in scratch_canaries.hosts(plan)}["services"] == ["192.168.20.8", "192.168.20.5"]

    def test_a_stand_in_address_with_two_listeners_is_held_once_since_the_kernel_refuses_it_twice(self):
        plan = {
            "zones": [
                {
                    "name": "egress",
                    "vlan": 45,
                    "gateway": "192.168.45.1",
                    "canary": "192.168.45.8",
                    "listeners": [{"address": "192.168.45.2", "port": 22}, {"address": "192.168.45.2", "port": 3128}],
                }
            ],
            "runner": {"address": "192.168.40.250", "mac": "02:00:00:00:00:01", "vlan": 40, "gateway": "192.168.40.1"},
        }

        assert {host["name"]: host["addresses"] for host in scratch_canaries.hosts(plan)}["egress"] == ["192.168.45.8", "192.168.45.2"]

    def test_the_sshd_answers_on_the_canary_for_the_key_given_and_nothing_else(self, tmp_path):
        config = scratch_canaries.sshd_config(tmp_path, "services", "192.168.20.8")

        assert "ListenAddress 192.168.20.8\n" in config
        assert f"AuthorizedKeysFile {tmp_path}/authorized_keys\n" in config
        assert "PasswordAuthentication no\n" in config
        assert "PermitRootLogin prohibit-password\n" in config

    def test_the_sshd_gives_the_session_no_terminal_and_no_forwarding(self, tmp_path):
        config = scratch_canaries.sshd_config(tmp_path, "services", "192.168.20.8").splitlines()

        assert {"PermitTTY no", "AllowTcpForwarding no", "AllowAgentForwarding no", "X11Forwarding no", "PermitTunnel no"} <= set(config)

    def test_redirects_are_refused_by_a_slash_key_so_a_dotted_interface_name_stays_one_name(self, monkeypatch):
        calls = []
        monkeypatch.setattr(scratch_canaries, "run", lambda *args, ns=None, check=True: calls.append((args, ns)))

        scratch_canaries.refuse_redirects("opc0p.40", "opnc-runner")

        assert calls == [(("sysctl", "-q", "-w", "net/ipv4/conf/opc0p.40/accept_redirects=0"), "opnc-runner")]

    def test_building_a_vlan_host_sets_every_redirect_key_in_slash_form(self, monkeypatch):
        calls = []
        host = {"name": "runner", "mac": "02:00:00:00:00:01", "vlan": 40, "addresses": ["192.168.40.250"], "gateway": "192.168.40.1"}
        monkeypatch.setattr(scratch_canaries, "run", lambda *args, ns=None, check=True: calls.append(args))
        monkeypatch.setattr(scratch_canaries, "filtering", lambda bridge: True)
        monkeypatch.setattr(scratch_canaries, "hosts", lambda plan: [host])

        scratch_canaries.build({}, "br", vlan=True)

        keys = [args[-1] for args in calls if args[0] == "sysctl"]
        assert "net/ipv4/conf/opc0p.40/accept_redirects=0" in keys
        assert all(key.startswith("net/ipv4/conf/") for key in keys)


class TestAZoneWhoseCanaryIsAVm:
    @pytest.fixture
    def plan(self, flows_path) -> dict:
        plan = scratch_plan.build_plan(load_flow_list(flows_path), VLANS)
        for zone in plan["zones"]:
            if zone["name"] == "services":
                zone["canary"] = None
        return plan

    def test_the_zone_host_holds_its_stand_ins_and_not_the_canary_address(self, plan):
        assert {host["name"]: host["addresses"] for host in scratch_canaries.hosts(plan)}["services"] == ["192.168.20.5"]

    def test_a_zone_with_no_stand_in_gets_no_namespace_for_a_default_route_to_fail_in(self):
        plan = scratch_plan.build_plan(load_flow_list(), scratch_plan.zone_vlans())
        coding = next(zone for zone in plan["zones"] if zone["name"] == "coding")
        assert coding["listeners"] == []
        coding["canary"] = None

        names = [host["name"] for host in scratch_canaries.hosts(plan)]

        assert "coding" not in names
        assert names[0] == scratch_canaries.RUNNER
        assert {zone["name"] for zone in plan["zones"] if zone["name"] != "coding"} <= set(names)

    def test_no_sshd_starts_for_it_and_the_other_zones_keep_theirs(self, plan, tmp_path, monkeypatch):
        started = []
        monkeypatch.setattr(scratch_canaries.subprocess, "Popen", lambda command, **kwargs: started.append(command) or type("P", (), {"pid": 1})())

        scratch_canaries.start(tmp_path, plan)

        sshd = [command[3] for command in started if "-D" in command]
        assert sorted(sshd) == sorted(f"opnc-{zone['name']}" for zone in plan["zones"] if zone["canary"])
        assert not (tmp_path / "sshd-services.conf").exists()
        assert any("serve" in command for command in started if command[3] == "opnc-services")

    def test_readiness_waits_for_no_ssh_on_it(self, plan, monkeypatch):
        asked = []
        monkeypatch.setattr(scratch_canaries, "listening", lambda zone, address, port: asked.append((zone, address, port)) or True)

        scratch_canaries.wait_ready(plan)

        expected = [(zone["name"], zone["canary"], 22) for zone in plan["zones"] if zone["canary"]]
        expected += [(zone["name"], item["address"], item["port"]) for zone in plan["zones"] for item in zone["listeners"]]
        assert sorted(asked) == sorted(expected)
        assert ("services", "192.168.20.8", 22) not in asked
        assert any(item[0] == "services" for item in asked)  # its stand-ins are still waited for


class TestRun:
    def test_a_command_in_a_zone_is_run_inside_its_namespace(self, monkeypatch):
        seen = []
        monkeypatch.setattr(
            scratch_canaries.subprocess, "run", lambda argv, **kwargs: seen.append((argv, kwargs)) or subprocess.CompletedProcess(argv, 0, "", "")
        )

        scratch_canaries.run("ip", "addr", ns="opnc-x")

        assert seen[0][0] == ["ip", "netns", "exec", "opnc-x", "ip", "addr"]
        assert seen[0][1]["capture_output"] is True

    def test_a_failing_command_stops_with_what_it_printed(self):
        with pytest.raises(SystemExit, match=r"sh -c echo oops >&2; exit 3 failed: oops"):
            scratch_canaries.run("sh", "-c", "echo oops >&2; exit 3")

    def test_a_failure_the_caller_expects_is_returned_not_raised(self):
        assert scratch_canaries.run("sh", "-c", "exit 3", check=False).returncode == 3


class TestMain:
    @pytest.fixture
    def calls(self, monkeypatch) -> list[tuple]:
        recorded: list[tuple] = []
        for name in ("serve", "pump", "relay", "teardown", "up"):
            monkeypatch.setattr(scratch_canaries, name, lambda *args, name=name: recorded.append((name, *args)) or 0)
        return recorded

    @pytest.fixture
    def as_root(self, monkeypatch):
        monkeypatch.setattr(os, "geteuid", lambda: 0)

    def test_serve_and_pump_take_a_port_as_a_number_and_need_no_root(self, calls, monkeypatch):
        monkeypatch.setattr(os, "geteuid", lambda: 1000)

        assert scratch_canaries.main(["x", "serve", "10.0.0.1", "80"]) == 0
        assert scratch_canaries.main(["x", "pump", "10.0.0.1", "22"]) == 0
        assert scratch_canaries.main(["x", "relay", "/state", "10.0.0.1", "22"]) == 0

        assert calls == [("serve", "10.0.0.1", 80), ("pump", "10.0.0.1", 22), ("relay", "/state", "10.0.0.1", "22")]

    def test_building_or_removing_namespaces_needs_root(self, calls, monkeypatch, capsys):
        monkeypatch.setattr(os, "geteuid", lambda: 1000)

        assert scratch_canaries.main(["x", "down"]) == 2
        assert scratch_canaries.main(["x", "up", "p", "b", "s", "k"]) == 2

        assert capsys.readouterr().out == "run as root\nrun as root\n"
        assert calls == []

    def test_down_removes_what_up_made(self, calls, as_root):
        assert scratch_canaries.main(["x", "down"]) == 0

        assert calls == [("teardown",)]

    @pytest.mark.parametrize(("extra", "vlan"), [([], True), (["--no-vlan"], False)], ids=["vlan", "no-vlan"])
    def test_up_takes_four_paths_and_may_turn_vlans_off_from_any_position(self, calls, as_root, extra, vlan):
        assert scratch_canaries.main(["x", "up", *extra, "plan.json", "br0", "/state", "key.pub"]) == 0

        assert calls == [("up", "plan.json", "br0", "/state", "key.pub", vlan)]

    @pytest.mark.parametrize(
        "argv",
        [
            pytest.param(["x"], id="no-command"),
            pytest.param(["x", "serve", "10.0.0.1"], id="serve-without-a-port"),
            pytest.param(["x", "down", "extra"], id="down-with-an-argument"),
            pytest.param(["x", "up", "plan.json", "br0", "/state"], id="up-without-a-key"),
        ],
    )
    def test_anything_else_prints_the_usage_and_exits_two(self, calls, as_root, capsys, argv):
        assert scratch_canaries.main(argv) == 2

        assert capsys.readouterr().out.startswith(scratch_canaries.__doc__)
        assert calls == []


UP_PLAN = {"zones": [{"name": "z", "canary": "10.0.0.2", "listeners": []}], "runner": {"address": "10.0.0.1"}}
READY_PLAN = {"zones": [{"name": "z", "canary": "10.0.0.2", "listeners": [{"address": "10.0.0.3", "port": 443}]}]}


class TestUp:
    @pytest.fixture
    def machine(self, tmp_path, monkeypatch) -> dict:
        events: list[str] = []
        plan = tmp_path / "plan.json"
        plan.write_text(json.dumps(UP_PLAN))
        key = tmp_path / "key.pub"
        key.write_text("ssh-ed25519 AAAA test\n")
        monkeypatch.setattr(scratch_canaries, "teardown", lambda: events.append("teardown"))
        monkeypatch.setattr(scratch_canaries, "run", lambda *args, **kwargs: events.append("keygen") or None)
        monkeypatch.setattr(scratch_canaries, "build", lambda plan, bridge, vlan: events.append("build"))
        monkeypatch.setattr(
            scratch_canaries, "start", lambda state, plan: events.append("start") or [type("P", (), {"pid": 41})(), type("P", (), {"pid": 42})()]
        )
        monkeypatch.setattr(scratch_canaries, "wait_ready", lambda plan: events.append("ready"))
        return {"events": events, "plan": str(plan), "key": str(key), "state": tmp_path / "state"}

    def test_it_clears_the_old_run_then_builds_starts_and_waits_in_that_order(self, machine, capsys):
        assert scratch_canaries.up(machine["plan"], "br0", str(machine["state"]), machine["key"], True) == 0

        assert machine["events"] == ["teardown", "keygen", "build", "start", "ready"]
        assert capsys.readouterr().out == "ready: 1 canaries, runner at 10.0.0.1\n"

    def test_it_records_the_key_the_pids_and_the_runner_namespace(self, machine):
        scratch_canaries.up(machine["plan"], "br0", str(machine["state"]), machine["key"], True)

        state = machine["state"]
        assert (state / "authorized_keys").read_text() == "ssh-ed25519 AAAA test\n"
        assert (state / "pids").read_text() == "41\n42\n"
        assert (state / "runner").read_text() == scratch_canaries.ns_name(scratch_canaries.RUNNER)

    def test_a_failure_while_building_removes_what_was_made_and_is_raised(self, machine, monkeypatch):
        def fail(plan, bridge, vlan):
            machine["events"].append("build")
            raise SystemExit("ip failed")

        monkeypatch.setattr(scratch_canaries, "build", fail)

        with pytest.raises(SystemExit, match="ip failed"):
            scratch_canaries.up(machine["plan"], "br0", str(machine["state"]), machine["key"], True)

        assert machine["events"][-1] == "teardown"
        assert not (machine["state"] / "runner").exists()


class TestWaitReady:
    def test_it_returns_once_everything_answers(self, monkeypatch):
        asked = []
        monkeypatch.setattr(scratch_canaries, "listening", lambda zone, address, port: asked.append(address) or True)

        assert scratch_canaries.wait_ready(READY_PLAN) is None
        assert asked

    def test_a_host_that_never_answers_is_named_when_the_time_is_up(self, monkeypatch):
        monkeypatch.setattr(scratch_canaries, "READY_SECONDS", 0)
        monkeypatch.setattr(scratch_canaries, "listening", lambda zone, address, port: False)

        with pytest.raises(SystemExit, match=r"nothing answers inside its own zone: .*10\.0\.0\.2.*10\.0\.0\.3"):
            scratch_canaries.wait_ready(READY_PLAN)

    def test_only_the_hosts_still_silent_are_asked_again(self, monkeypatch):
        asked = []
        monkeypatch.setattr(scratch_canaries.time, "sleep", lambda seconds: None)

        def listening(zone, address, port):
            asked.append(address)
            return address == "10.0.0.2" or asked.count(address) > 1

        monkeypatch.setattr(scratch_canaries, "listening", listening)

        scratch_canaries.wait_ready(READY_PLAN)

        assert asked == ["10.0.0.2", "10.0.0.3", "10.0.0.3"]


NEEDS = ("ip", "nft", "sshd", "ssh", "ssh-keygen")
can_build = os.geteuid() == 0 and all(shutil.which(tool) for tool in NEEDS)


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    root = tmp_path_factory.mktemp("lab")
    state = root / "state"
    key = root / "key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    flows = root / "flows.yaml"
    flows.write_text(yaml.safe_dump(FLOWS))
    plan = root / "plan.json"
    plan.write_text(json.dumps(scratch_plan.build_plan(load_flow_list(flows), VLANS)))
    scratch_canaries.teardown()
    subprocess.run(["ip", "link", "add", BRIDGE, "type", "bridge"], check=True)
    subprocess.run(["ip", "link", "set", BRIDGE, "up"], check=True)
    gateway()
    assert scratch_canaries.main(["x", "up", str(plan), BRIDGE, str(state), f"{key}.pub", "--no-vlan"]) == 0
    yield {"state": state, "key": key, "flows": flows}
    scratch_canaries.teardown()
    subprocess.run(["ip", "netns", "del", GATEWAY_NS], check=False)
    subprocess.run(["ip", "link", "del", "opngw"], check=False)
    subprocess.run(["ip", "link", "del", BRIDGE], check=False)


def gateway() -> None:
    """A router in its own namespace with an address in each zone, on the bridge, forwarding only what a rule allows."""
    run = subprocess.run
    run(["ip", "netns", "add", GATEWAY_NS], check=True)
    run(["ip", "link", "add", "opngw", "type", "veth", "peer", "name", "opngwp"], check=True)
    run(["ip", "link", "set", "opngwp", "netns", GATEWAY_NS], check=True)
    run(["ip", "link", "set", "opngw", "master", BRIDGE], check=True)
    run(["ip", "link", "set", "opngw", "up"], check=True)
    for command in (
        ["ip", "link", "set", "lo", "up"],
        ["ip", "link", "set", "opngwp", "up"],
        ["ip", "addr", "add", "192.168.20.1/24", "dev", "opngwp"],
        ["ip", "addr", "add", "192.168.40.1/24", "dev", "opngwp"],
        ["sysctl", "-q", "-w", "net.ipv4.ip_forward=1"],
        ["sysctl", "-q", "-w", "net.ipv4.conf.all.send_redirects=0"],
        ["sysctl", "-q", "-w", "net.ipv4.conf.opngwp.send_redirects=0"],
    ):
        run(["ip", "netns", "exec", GATEWAY_NS, *command], check=True)


def rules(allowed: list[str]) -> None:
    text = "flush ruleset\ntable ip filter {\n chain forward {\n  type filter hook forward priority 0; policy drop;\n  ct state established,related accept\n"
    text += "".join(f"  {rule} accept\n" for rule in allowed) + " }\n}\n"
    subprocess.run(["ip", "netns", "exec", GATEWAY_NS, "nft", "-f", "-"], input=text, text=True, check=True)


@pytest.mark.skipif(not can_build, reason="builds namespaces and daemons: needs root, ip, nft, sshd, ssh and ssh-keygen")
class TestAgainstAStandInGateway:
    """The runner through the relay to canaries behind a router whose forward rules the test changes."""

    RUNNER_TO_SERVICES = "ip saddr 192.168.40.250 ip daddr 192.168.20.8 tcp dport 22"
    DESKTOPS_TO_VAULT = "ip saddr 192.168.40.8 ip daddr 192.168.20.5 tcp dport 8200"

    def run_runner(self, lab, capsys, *extra: str) -> tuple[int, str]:
        proxy = f"{sys.executable} {PACKAGE} relay {lab['state']} %h %p"
        ssh = f"ssh -i {lab['key']} -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o 'ProxyCommand={proxy}'"
        code = runner.main(["--ssh-user", "root", "--ssh-command", ssh, "--flows", str(lab["flows"]), *extra])
        return code, capsys.readouterr().out

    def test_every_flow_passes_when_the_gateway_forwards_what_the_flows_allow(self, lab, capsys):
        rules([self.RUNNER_TO_SERVICES, self.DESKTOPS_TO_VAULT])

        code, out = self.run_runner(lab, capsys)

        assert code == 0, out
        assert out.count("PASS ") == 5

    def test_removing_the_rule_an_allow_flow_depends_on_makes_its_probe_fail(self, lab, capsys):
        rules([self.RUNNER_TO_SERVICES])

        code, out = self.run_runner(lab, capsys, "--flow", "desktops-vault-allowed")

        assert code == 1
        assert out.startswith("FAIL desktops-vault-allowed")

    def test_the_probe_passes_again_when_the_rule_is_put_back(self, lab, capsys):
        rules([self.RUNNER_TO_SERVICES, self.DESKTOPS_TO_VAULT])

        code, out = self.run_runner(lab, capsys, "--flow", "desktops-vault-allowed")

        assert code == 0, out

    def test_a_deny_fails_when_the_gateway_lets_the_attempt_through(self, lab, capsys):
        rules([self.RUNNER_TO_SERVICES, "ip saddr 192.168.40.8 ip daddr 192.168.20.8 tcp dport 22"])

        code, out = self.run_runner(lab, capsys, "--flow", "desktops-to-services-canary-denied")

        assert code == 1
        assert "FAIL desktops-to-services-canary-denied" in out

    def test_a_canary_the_runner_cannot_reach_fails_every_flow_from_its_zone(self, lab, capsys):
        rules([])

        code, out = self.run_runner(lab, capsys, "--flow", "services-canary-ssh")

        assert code == 1
        assert out.startswith("FAIL services-canary-ssh")

    def test_down_removes_every_namespace_and_link(self, lab):
        scratch_canaries.teardown()

        listing = subprocess.run(["ip", "netns", "list"], capture_output=True, text=True, check=True).stdout
        links = subprocess.run(["ip", "-o", "link", "show"], capture_output=True, text=True, check=True).stdout

        assert scratch_canaries.NS_PREFIX + "runner" not in listing
        assert f" {scratch_canaries.LINK_PREFIX}0" not in links
