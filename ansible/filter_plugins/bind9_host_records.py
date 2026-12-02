"""bind9_host_record_errors: what is wrong with the host zone's generated A records.

The bind9 role renders one A record for each host it is given an address for, named after the host. This
asks whether those records can be rendered without a refused name, a name given twice or a zone that is
not there, so the role stops before a zone file is written and a bad entry never reaches the live zone.
Pure Python over the values the role was given, so it is tested directly
(ansible/tests/test_bind9_host_records.py) rather than through an Ansible run.
"""

from __future__ import annotations

import re
from typing import Any


def _static_names(zones: list[dict[str, Any]], host_domain: str) -> set[str]:
    """The lower-cased names the host zone's `extra_records` already hold."""
    names: set[str] = set()
    for zone in zones:
        value = zone.get("value")
        if zone.get("key") != host_domain or not isinstance(value, dict):
            continue
        for record in value.get("extra_records") or []:
            if isinstance(record, dict) and isinstance(record.get("name"), str):
                names.add(record["name"].lower())
    return names


def bind9_host_record_errors(host_addresses: dict[str, str], all_zones: list[dict[str, Any]], host_domain: str, label_re: str) -> list[str]:
    """One message per problem: a name that is not one DNS label, a name held twice, no zone to hold the records."""
    errors: list[str] = []
    hosts = list(host_addresses)

    pattern = re.compile(label_re)
    invalid = [host for host in hosts if pattern.fullmatch(host) is None]
    if invalid:
        errors.append(f"A host zone record is named after its host, which must be one DNS label. These are not a single DNS label: {', '.join(invalid)}")

    # Without this a host would get two records under one name, and a resolver would hand out either address.
    static = _static_names(all_zones, host_domain)
    twice = [host for host in hosts if host in static]
    if twice:
        errors.append(f"{', '.join(twice)} has a generated record and a static record in {host_domain}. Remove the static one from `dns_zones`.")

    # Without this the generated records would be dropped and the deploy would report nothing wrong.
    if hosts and host_domain not in {zone.get("key") for zone in all_zones}:
        errors.append(f"{', '.join(hosts)} need records in {host_domain}, but no host declares a zone with that name.")
    return errors


class FilterModule:
    def filters(self) -> dict[str, Any]:
        return {"bind9_host_record_errors": bind9_host_record_errors}
