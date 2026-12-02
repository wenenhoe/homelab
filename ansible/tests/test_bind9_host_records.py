"""Unit tests for filter_plugins/bind9_host_records.py.

The filter is a pure function, so it is imported directly. A spec checks that `bind9_host_addresses` is a
dictionary and the zones a list, not what the host names are, so each refused case is a well-typed value
the filter refuses. The role's `invalid_host_records` scenario proves the filter is wired in.
"""

from __future__ import annotations

import pytest
from bind9_host_records import bind9_host_record_errors

HOST_DOMAIN = "internal.example.test"
LABEL_RE = "^[a-z]([a-z0-9-]{0,61}[a-z0-9])?$"
ZONES = [{"key": HOST_DOMAIN, "value": {"extra_records": [{"name": "@", "type": "NS", "value": "ns1."}, {"name": "pve", "type": "A", "value": "192.0.2.20"}]}}]
NOT_A_LABEL = "A host zone record is named after its host, which must be one DNS label. These are not a single DNS label: "
TWICE = " has a generated record and a static record in internal.example.test. Remove the static one from `dns_zones`."
NO_ZONE = " need records in internal.example.test, but no host declares a zone with that name."


def errors(addresses, zones=ZONES):
    return bind9_host_record_errors(addresses, zones, HOST_DOMAIN, LABEL_RE)


class TestAccepted:
    @pytest.mark.parametrize(
        ("addresses", "zones"),
        [
            pytest.param({"tofu-vm": "192.0.2.50"}, ZONES, id="one-generated-host"),
            pytest.param({}, [], id="no-generated-host-and-no-host-zone"),
            pytest.param({"tofu-vm": "192.0.2.50"}, [{"key": HOST_DOMAIN, "value": {}}], id="a-host-zone-with-no-static-records"),
            pytest.param({"a" * 63: "192.0.2.50"}, ZONES, id="a-name-of-63-characters"),
            pytest.param({"a": "192.0.2.50"}, ZONES, id="a-one-character-name"),
            pytest.param(
                {"pve": "192.0.2.20"},
                [{"key": HOST_DOMAIN, "value": {}}, {"key": "svc.example.test", "value": {"extra_records": [{"name": "pve"}]}}],
                id="a-name-another-zone-holds-by-hand",
            ),
            pytest.param({"tofu-vm": "192.0.2.50"}, [{"key": HOST_DOMAIN, "value": {"extra_records": None}}], id="a-null-record-list"),
        ],
    )
    def test_reports_nothing(self, addresses, zones):
        assert errors(addresses, zones) == []


class TestNames:
    @pytest.mark.parametrize(
        "name",
        [
            pytest.param("tofu-vm-", id="ending-in-a-hyphen"),
            pytest.param("a" * 64, id="of-64-characters"),
            pytest.param("2tofu-vm", id="starting-with-a-digit"),
            pytest.param("tofu_vm", id="with-an-underscore"),
            pytest.param("Tofu-VM", id="in-upper-case"),
            pytest.param("tofu-vm\n", id="with-a-trailing-newline"),
            pytest.param("", id="empty"),
            pytest.param("tofu.vm", id="with-a-dot"),
        ],
    )
    def test_that_is_not_one_label_is_refused(self, name):
        assert errors({name: "192.0.2.50"}) == [NOT_A_LABEL + name]

    def test_a_good_host_beside_a_bad_one_names_only_the_bad_one(self):
        assert errors({"tofu-vm": "192.0.2.50", "tofu_vm": "192.0.2.51"}) == [NOT_A_LABEL + "tofu_vm"]

    def test_every_bad_name_is_listed_in_host_order(self):
        assert errors({"b_": "192.0.2.50", "ok": "192.0.2.51", "a_": "192.0.2.52"}) == [NOT_A_LABEL + "b_, a_"]


class TestStaticRecords:
    def test_a_host_the_host_zone_already_names(self):
        assert errors({"pve": "192.0.2.20"}) == ["pve" + TWICE]

    def test_a_host_the_host_zone_names_in_other_case(self):
        zones = [{"key": HOST_DOMAIN, "value": {"extra_records": [{"name": "PVE", "type": "A", "value": "192.0.2.20"}]}}]
        assert errors({"pve": "192.0.2.20"}, zones) == ["pve" + TWICE]

    def test_every_such_host_is_listed(self):
        zones = [{"key": HOST_DOMAIN, "value": {"extra_records": [{"name": "a"}, {"name": "b"}]}}]
        assert errors({"b": "192.0.2.1", "ok": "192.0.2.2", "a": "192.0.2.3"}, zones) == ["b, a" + TWICE]

    def test_a_record_with_no_name_is_skipped(self):
        zones = [{"key": HOST_DOMAIN, "value": {"extra_records": [{"type": "NS"}, {"name": None}]}}]
        assert errors({"pve": "192.0.2.20"}, zones) == []


class TestHostZone:
    def test_a_generated_host_and_no_host_zone(self):
        assert errors({"tofu-vm": "192.0.2.50"}, []) == ["tofu-vm" + NO_ZONE]

    def test_a_generated_host_and_only_another_zone(self):
        assert errors({"tofu-vm": "192.0.2.50"}, [{"key": "svc.example.test", "value": {}}]) == ["tofu-vm" + NO_ZONE]

    def test_every_host_is_listed(self):
        assert errors({"a": "192.0.2.1", "b": "192.0.2.2"}, []) == ["a, b" + NO_ZONE]


def test_a_bad_name_and_a_name_held_twice_are_reported_together():
    found = errors({"pve": "192.0.2.20", "Bad": "192.0.2.21"})
    assert found == [NOT_A_LABEL + "Bad", "pve" + TWICE]
