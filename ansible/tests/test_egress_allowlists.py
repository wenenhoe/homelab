"""The egress proxies' allowlists, rendered from their one source (ADR 0116).

The role checks the source's shape with a filter and writes Squid's configuration from a template. The filter is imported
directly and the template is rendered through Ansible's own templating, both against the repository's real source and against
copies of it with one thing wrong, so a consumer with no allowlist and a name written for the wrong tier fail here and not on
a proxy. The role's `invalid_input` scenario proves the role hands the filter its own values."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template
from egress_proxy import egress_proxy_errors

REPO = Path(__file__).resolve().parents[2]
ROLE = REPO / "ansible/roles/egress_proxy"
SOURCE = REPO / "ansible/inventory/group_vars/egress_proxy.yaml"
ADDRESS = "192.168.45.2"
OWNERS = "Every consumer needs an allowlist under its name in egress_allowlists, and every allowlist a consumer."
REPEATS = "egress_consumers must not repeat a name or an address."
NAMES = "Every name allowed to canary must be a lower-case host name with at least two labels, or one with a leading dot for its whole domain."
TIER = "egress_proxy_tier must be trusted or untrusted."


def render(text: str, variables: dict) -> object:
    # Ansible renders a string only when it is marked as a template, as a task file's values are.
    return Templar(loader=DataLoader(), variables=variables).template(trust_as_template(text))


def inputs(tier: str, source: dict) -> dict:
    return {**source, "egress_proxy_tier": tier, "egress_proxy_listen_address": ADDRESS}


def refusals(variables: dict) -> list[str]:
    """The messages the filter gives for these variables."""
    return egress_proxy_errors(
        variables["egress_consumers"],
        variables["egress_allowlists"],
        variables["egress_proxy_tier"],
        variables["egress_proxy_port"],
        variables["egress_proxy_listen_address"],
    )


def config(tier: str, source: dict) -> str:
    return render((ROLE / "templates/squid.conf.j2").read_text(), inputs(tier, source))


@pytest.fixture(scope="module")
def source() -> dict:
    return yaml.safe_load(SOURCE.read_text())


@pytest.fixture(scope="module")
def both_tiers(source) -> dict:
    """The real source with an untrusted consumer added, so each tier has something the other must not render."""
    both = copy.deepcopy(source)
    both["egress_consumers"].append({"name": "untrusted-canary", "tier": "untrusted", "address": "192.168.30.8"})
    both["egress_allowlists"]["untrusted-canary"] = ["tailscale.example.net"]
    return both


@pytest.mark.parametrize("tier", ["trusted", "untrusted"])
def test_the_repositorys_source_passes_every_check_for_each_tier(source, tier):
    assert refusals(inputs(tier, source)) == []


def test_a_consumer_with_no_allowlist_is_refused_on_both_tiers_hosts(source):
    broken = copy.deepcopy(source)
    del broken["egress_allowlists"][broken["egress_consumers"][0]["name"]]

    assert refusals(inputs("trusted", broken)) == [OWNERS]
    assert refusals(inputs("untrusted", broken)) == [OWNERS]


def test_a_consumer_with_an_empty_allowlist_is_refused(source):
    broken = copy.deepcopy(source)
    broken["egress_allowlists"][broken["egress_consumers"][0]["name"]] = []

    assert refusals(inputs("trusted", broken)) == ["The allowlist of canary must be a non-empty list."]


def test_an_allowlist_that_no_consumer_owns_is_refused(source):
    broken = copy.deepcopy(source)
    broken["egress_allowlists"]["nobody"] = ["example.org"]

    assert refusals(inputs("trusted", broken)) == [OWNERS]


def test_two_consumers_at_one_address_are_refused_since_the_address_keys_the_allowlist(source):
    broken = copy.deepcopy(source)
    broken["egress_consumers"].append({"name": "twin", "tier": "trusted", "address": broken["egress_consumers"][0]["address"]})
    broken["egress_allowlists"]["twin"] = ["example.org"]

    assert refusals(inputs("trusted", broken)) == [REPEATS]


@pytest.mark.parametrize(
    "name", ["evil.example.org\nhttp_access allow all", "has space.example.org", "Upper.example.org", "localhost", "*.example.org", ".", ""]
)
def test_a_name_that_could_start_a_directive_or_is_no_host_name_is_refused(source, name):
    broken = copy.deepcopy(source)
    broken["egress_allowlists"][broken["egress_consumers"][0]["name"]].append(name)

    assert refusals(inputs("trusted", broken)) == [NAMES]


@pytest.mark.parametrize("tier", ["Trusted", "", "both"])
def test_a_tier_that_is_not_one_of_the_two_is_refused(source, tier):
    assert refusals(inputs(tier, source)) == [TIER]


@pytest.mark.parametrize("port", [80, 1023, 65536, "3128", True, None])
def test_a_port_that_is_not_an_unprivileged_port_number_is_refused(source, port):
    assert refusals({**inputs("trusted", source), "egress_proxy_port": port}) == ["egress_proxy_port must be an integer from 1024 to 65535."]


@pytest.mark.parametrize("address", ["*", "0.0.0.0/0", "192.168.45.256", "192.168.45.2\n", "", None])
def test_a_listen_address_that_is_not_one_literal_address_is_refused(source, address):
    assert refusals({**inputs("trusted", source), "egress_proxy_listen_address": address}) == ["egress_proxy_listen_address must be one literal IPv4 address."]


@pytest.mark.parametrize("address", ["192.168.45.0/24", "any", "192.168.40.300", "192.168.40.8\nhttp_access allow all"])
def test_a_consumer_that_is_not_one_literal_address_is_refused(source, address):
    broken = copy.deepcopy(source)
    broken["egress_consumers"][0]["address"] = address

    assert refusals(inputs("trusted", broken)) == [
        "Every egress_consumers entry needs a lower-case name, a tier of trusted or untrusted and one literal IPv4 address."
    ]


@pytest.mark.parametrize("name", ["Canary", "has space", "canary\nhttp_access allow all", "1canary", ""])
def test_a_consumer_name_that_could_start_a_directive_is_refused(source, name):
    broken = copy.deepcopy(source)
    broken["egress_allowlists"][name] = broken["egress_allowlists"].pop(broken["egress_consumers"][0]["name"])
    broken["egress_consumers"][0]["name"] = name

    assert refusals(inputs("trusted", broken)) == [
        "Every egress_consumers entry needs a lower-case name, a tier of trusted or untrusted and one literal IPv4 address."
    ]


@pytest.mark.parametrize("consumers", [[], "canary", None, ["canary"]])
def test_consumers_that_are_no_list_of_entries_are_refused(source, consumers):
    assert refusals({**inputs("trusted", source), "egress_consumers": consumers})


def test_an_allowlists_value_that_is_no_mapping_is_refused(source):
    assert refusals({**inputs("trusted", source), "egress_allowlists": ["pypi.org"]}) == [
        "egress_allowlists must be a mapping from a consumer's name to its allowed names."
    ]


def test_a_single_string_for_an_allowlist_is_refused_since_it_would_be_read_one_character_at_a_time(source):
    broken = copy.deepcopy(source)
    broken["egress_allowlists"][broken["egress_consumers"][0]["name"]] = "pypi.org"

    assert refusals(inputs("trusted", broken)) == ["The allowlist of canary must be a non-empty list."]


def test_the_rendering_holds_something_to_search_for_so_an_absent_name_means_something(source):
    rendered = config("trusted", source)

    assert f"http_port {ADDRESS}:{source['egress_proxy_port']}\n" in rendered
    assert "pypi.org" in rendered


@pytest.mark.parametrize(("tier", "other"), [("trusted", "untrusted"), ("untrusted", "trusted")])
def test_a_tier_renders_its_consumers_names_and_addresses_and_none_of_the_others(both_tiers, tier, other):
    consumers = both_tiers["egress_consumers"]
    own = [consumer for consumer in consumers if consumer["tier"] == tier]
    foreign = [consumer for consumer in consumers if consumer["tier"] == other]
    rendered = config(tier, both_tiers)

    assert own
    assert foreign
    for consumer in own:
        assert f"src {consumer['address']}/32" in rendered
        assert all(name in rendered for name in both_tiers["egress_allowlists"][consumer["name"]])
    for consumer in foreign:
        assert f"{consumer['address']}" not in rendered
        assert f"from_{consumer['name']} " not in rendered
        assert f"to_{consumer['name']} " not in rendered
        assert not any(name in rendered for name in both_tiers["egress_allowlists"][consumer["name"]])


def test_each_allow_rule_pairs_a_consumers_address_with_that_consumers_names_and_the_last_rule_denies_all(both_tiers):
    lines = config("trusted", both_tiers).splitlines()
    allows = [line for line in lines if line.startswith("http_access allow")]
    sources = {line.split()[1]: line.split()[3] for line in lines if line.startswith("acl from_")}
    destinations = {line.split()[1]: line.split()[3:] for line in lines if line.startswith("acl to_")}

    assert allows
    for allow in allows:
        parts = allow.split()
        consumer = next(part for part in parts if part.startswith("from_")).removeprefix("from_")
        assert f"to_{consumer}" in parts
        assert sources[f"from_{consumer}"] == f"{next(c for c in both_tiers['egress_consumers'] if c['name'] == consumer)['address']}/32"
        assert destinations[f"to_{consumer}"] == both_tiers["egress_allowlists"][consumer]
    assert [line for line in lines if line.startswith("http_access")][-1] == "http_access deny all"
