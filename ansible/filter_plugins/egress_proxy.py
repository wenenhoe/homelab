"""egress_proxy_errors: what is wrong with the one source and the inputs the egress_proxy role writes into Squid.

A name is written into Squid's configuration, so the role accepts only the shapes below: a value with a space
or a newline would start a new directive. A host with no allowlist reaches nothing, so a consumer without one is
a mistake and not a closed door; it is checked for every tier, so a change to one tier's source is refused on the
other tier's host too. Pure Python over the values the role was given, so it is tested directly
(ansible/tests/test_egress_allowlists.py) rather than through an Ansible run.

Every pattern must match the whole value: a value with a trailing newline is refused.
"""

from __future__ import annotations

import re
from typing import Any

_TIERS = ("trusted", "untrusted")
_ADDRESS = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){3}")
_CONSUMER = re.compile(r"[a-z][a-z0-9-]*")
_NAME = re.compile(r"\.?([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}")


def _matches(pattern: re.Pattern[str], value: Any) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _is_address(value: Any) -> bool:
    return _matches(_ADDRESS, value) and all(int(octet) <= 255 for octet in value.split("."))


def _is_list(value: Any) -> bool:
    return isinstance(value, list | tuple)


def _consumer_errors(consumers: Any) -> list[str]:
    if not _is_list(consumers) or len(consumers) == 0:
        return ["egress_consumers must be a non-empty list."]
    errors: list[str] = []
    entries = [consumer for consumer in consumers if isinstance(consumer, dict)]
    if len(entries) != len(consumers) or any(
        not _matches(_CONSUMER, entry.get("name")) or entry.get("tier") not in _TIERS or not _is_address(entry.get("address")) for entry in entries
    ):
        errors.append("Every egress_consumers entry needs a lower-case name, a tier of trusted or untrusted and one literal IPv4 address.")
        return errors
    # An address keys one allowlist, so two consumers at one address would share the wider of them, and a
    # repeated name would give one consumer another's list.
    if len({entry["name"] for entry in entries}) != len(entries) or len({entry["address"] for entry in entries}) != len(entries):
        errors.append("egress_consumers must not repeat a name or an address.")
    return errors


def _allowlist_errors(consumers: Any, allowlists: Any) -> list[str]:
    if not isinstance(allowlists, dict):
        return ["egress_allowlists must be a mapping from a consumer's name to its allowed names."]
    errors: list[str] = []
    owners = {entry["name"] for entry in (consumers if _is_list(consumers) else []) if isinstance(entry, dict) and isinstance(entry.get("name"), str)}
    if owners - set(allowlists) or set(allowlists) - owners:
        errors.append("Every consumer needs an allowlist under its name in egress_allowlists, and every allowlist a consumer.")
    for owner, names in allowlists.items():
        if not _is_list(names) or len(names) == 0:
            errors.append(f"The allowlist of {owner} must be a non-empty list.")
        elif not all(_matches(_NAME, name) for name in names):
            errors.append(
                f"Every name allowed to {owner} must be a lower-case host name with at least two labels, or one with a leading dot for its whole domain."
            )
    return errors


def egress_proxy_errors(consumers: Any, allowlists: Any, tier: Any, port: Any, listen_address: Any) -> list[str]:
    """One message per refused input: the tier, the port, the listen address, the consumers and the allowlists."""
    errors: list[str] = []
    if tier not in _TIERS:
        errors.append("egress_proxy_tier must be trusted or untrusted.")
    if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
        errors.append("egress_proxy_port must be an integer from 1024 to 65535.")
    if not _is_address(listen_address):
        errors.append("egress_proxy_listen_address must be one literal IPv4 address.")
    return [*errors, *_consumer_errors(consumers), *_allowlist_errors(consumers, allowlists)]


class FilterModule:
    def filters(self) -> dict[str, Any]:
        return {"egress_proxy_errors": egress_proxy_errors}
