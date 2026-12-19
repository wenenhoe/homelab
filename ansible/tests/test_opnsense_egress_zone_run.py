"""The egress-zone scratch run agrees with the gateway play and the flow list it runs against.

The spec carries its own copy of the play's flows, with rows added that admit the operator hosts to each zone's canary, and names the
addresses its controls and its source depend on, so a change to the play or the flow list has to reach it or these fail."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
CANARY_ROWS = {
    "egress": ["desktops", "management"],
    "management": ["desktops"],
    "isolated": ["desktops"],
    "experimental": ["desktops"],
    "dmz": ["desktops"],
    "coding": ["desktops"],
}
# Zones the run has a canary for besides the egress zone's own; the scratch zone has none on a scratch gateway.
OTHER_ZONES = ("services", "management", "isolated", "experimental", "dmz", "coding")


@pytest.fixture(scope="module")
def defaults() -> dict:
    return yaml.safe_load((REPO / "ansible/roles/opnsense_gateway/defaults/main.yaml").read_text())


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load((REPO / "tofu/scratch/opnsense/runs/egress-zone.yaml").read_text())


@pytest.fixture(scope="module")
def flow_list() -> dict:
    return yaml.safe_load((REPO / "tools/network_checks/flows.yaml").read_text())


def flows_by_id(flow_list: dict) -> dict[str, dict]:
    return {flow["id"]: flow for flow in flow_list["flows"]}


def step(spec: dict, step_id: str) -> dict:
    return next(item for item in spec["steps"] if item["id"] == step_id)


def test_the_flows_are_the_plays_own_with_the_rows_that_admit_the_operator_hosts_to_the_canaries(spec, defaults):
    flows = spec["gateway"]["play_vars"]["opnsense_gateway_flows"]
    plays = defaults["opnsense_gateway_flows"]
    added = [
        {
            "name": f"operator hosts to the {zone} canary over SSH",
            "zones": zones,
            "source": "operator_hosts",
            "destination": f"net_{zone}",
            "protocol": "TCP",
            "port": "22",
        }
        for zone, zones in CANARY_ROWS.items()
    ]

    assert flows[: len(plays)] == plays
    assert flows[len(plays) :] == added
    assert "scratch_wan" in plays[-1]  # the play's last flow is the scratch zone's, which a scratch run switches off


def test_the_zones_canary_is_a_scratch_vm_on_a_gateway_seeded_with_the_zones_vlan(spec, defaults):
    zone = next(zone for zone in defaults["opnsense_gateway_zones"] if zone["name"] == "egress")

    assert spec["canary_vm"] == {"zone": "egress"}
    assert zone["vlan"] in spec["gateway"]["vlans"]
    assert {zone["vlan"] for zone in defaults["opnsense_gateway_zones"] if "scratch_wan" not in zone} <= set(spec["gateway"]["vlans"])


def test_the_operator_hosts_hold_the_runners_host_and_the_desktops_canary_and_not_the_zones_canary(spec, flow_list):
    hosts = spec["gateway"]["play_vars"]["opnsense_gateway_operator_hosts"]

    assert "192.168.40.250" in hosts
    assert flow_list["zones"]["desktops"]["canary"] in hosts
    assert flow_list["zones"]["egress"]["canary"] not in hosts


def test_every_deny_from_the_zone_and_into_its_canary_is_tried_by_a_step_and_each_of_its_controls_is_an_allow(spec, flow_list):
    by_id = flows_by_id(flow_list)
    tried = {flow_id for name in ("egress-isolation", "proxy-flows", "node-probe") for flow_id in step(spec, name)["flows"]["ids"]}
    wanted = {
        flow_id
        for flow_id, flow in by_id.items()
        if flow["expect"] == "deny"
        and "scratch" not in flow_id
        and "tunnel" not in flow.get("tags", [])
        and (flow["from"] == "egress" or "192.168.45." in flow["to"]["address"])
    }

    # A tunnel flow needs the real proxy, and the zone's stand-in at its address only accepts a connection, so no step tries one.
    # The desktops canary is an operator host in this run, which the added row admits to the zone's canary, so that one deny cannot hold here.
    assert wanted - {"desktops-to-egress-canary-denied"} <= tried
    assert {by_id[by_id[flow_id]["control"]]["expect"] for flow_id in tried if by_id[flow_id]["expect"] == "deny"} == {"allow"}


def test_the_proxy_flows_are_admitted_from_the_desktops_canary_and_refused_to_every_other_zones_canary(spec, flow_list):
    by_id = flows_by_id(flow_list)
    ids = step(spec, "proxy-flows")["flows"]["ids"]
    allowed = {flow_id for flow_id in ids if by_id[flow_id]["expect"] == "allow"}
    denied = {by_id[flow_id]["from"] for flow_id in ids if by_id[flow_id]["expect"] == "deny"}

    assert allowed == {"desktops-egress-proxy-port", "desktops-egress-proxy-ssh"}
    assert denied == set(OTHER_ZONES)
    assert {by_id[flow_id]["to"]["address"] for flow_id in ids} == {"192.168.45.2"}


def test_the_node_probe_denies_come_from_the_zone_and_are_controlled_from_the_admitted_desktops_canary(spec, flow_list, defaults):
    by_id = flows_by_id(flow_list)
    ids = step(spec, "node-probe")["flows"]["ids"]
    node = defaults["opnsense_gateway_hosts"]["host_proxmox_node"]

    assert ids
    for flow_id in ids:
        flow = by_id[flow_id]
        control = by_id[flow["control"]]
        assert (flow["from"], flow["expect"], flow["to"]["address"]) == ("egress", "deny", node)
        assert (control["from"], control["to"]) == ("desktops", flow["to"])
    assert {by_id[flow_id]["to"]["port"] for flow_id in ids} == {22, 8006}
