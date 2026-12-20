"""The checks on the endpoints the temporary rule for a down proxy admits (ADR 0116).

The rule is a pass for the operator hosts, so an endpoint that is a network or a wildcard would widen it. The role's assertion is rendered here
through Ansible's own templating, against values that are literal hosts and against values that are not."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template

ROLE = Path(__file__).resolve().parents[1] / "roles/opnsense_gateway"
ZONES = [{"name": "management"}, {"name": "services"}]


def refused(endpoints: object, zone: str = "management") -> bool:
    tasks = yaml.safe_load((ROLE / "tasks/policy.yaml").read_text())
    task = next(task for task in tasks if task.get("name") == "Require the endpoints the temporary rule admits")
    variables = {
        "opnsense_gateway_bypass_endpoints": endpoints,
        "opnsense_gateway_bypass_zone": zone,
        "opnsense_gateway_live_zones": ZONES,
        "opnsense_gateway_bypass_endpoint_pattern": task["vars"]["opnsense_gateway_bypass_endpoint_pattern"],
    }
    templar = Templar(loader=DataLoader(), variables=variables)
    return not all(templar.template(trust_as_template("{{ " + condition + " }}")) for condition in task["ansible.builtin.assert"]["that"])


@pytest.mark.parametrize("endpoints", [["registry.opentofu.org"], ["192.0.2.10", "storage.example.net"], ["a1.b2-c.example.org"]])
def test_literal_hosts_are_accepted(endpoints):
    assert not refused(endpoints)


@pytest.mark.parametrize(
    "endpoints",
    [[], "registry.opentofu.org", ["*.example.net"], ["192.0.2.0/24"], ["any"], ["example.net\nhttp"], ["storage.example.net", ""], ["Registry.example.net"]],
)
def test_an_endpoint_that_is_not_one_literal_host_is_refused(endpoints):
    assert refused(endpoints)


def test_a_zone_the_play_does_not_have_is_refused():
    assert refused(["registry.opentofu.org"], zone="nowhere")
