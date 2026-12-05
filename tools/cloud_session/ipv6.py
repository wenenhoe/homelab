"""The edits a cloud session makes to a copy of the checkout so scenarios run on its kernel, which has no IPv6.

The kernel is booted with `ipv6.disable=1`: `/proc/net/if_inet6` and `/proc/sys/net/ipv6` do not exist. A container that binds an IPv6
address exits with `Address family not supported by protocol`, and `sysctl` on a `net.ipv6.*` key exits 1. The repository never uses IPv6
(bind9 is set to listen on IPv4 only), so each edit leaves out the IPv6 part and nothing else. They are applied to a copy, never to the
checkout, by `cloud_session.molecule` (docs/topics/engineering/hosted-sessions.md).

Standard library only: it runs on the machine's own python3 before anything is installed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

LLDAP = "lldap binds [::] and exits"
PROXY = "the docker-socket-proxy binds :::2375 and exits"
SYSCTL = "sysctl cannot reach a net.ipv6 key"

LLDAP_HOSTS = "LLDAP_LDAP_HOST=0.0.0.0\nLLDAP_HTTP_HOST=0.0.0.0\n"
LLDAP_ENV_ANCHOR = "LLDAP_JWT_SECRET: molecule-test-jwt-secret\n"


@dataclass(frozen=True)
class Edit:
    """One replacement in one file of the checkout: `old` occurs there once, and the roles are those whose scenarios need the edit."""

    path: str
    old: str
    new: str
    roles: tuple[str, ...]
    why: str


def lldap_env(indent: int) -> tuple[str, str]:
    """The lldap environment of a scenario's own `docker_container` task, which binds IPv4 only once given these two."""
    pad = " " * indent
    return f"{pad}{LLDAP_ENV_ANCHOR}", f"{pad}{LLDAP_ENV_ANCHOR}{pad}LLDAP_LDAP_HOST: 0.0.0.0\n{pad}LLDAP_HTTP_HOST: 0.0.0.0\n"


_HELPER_OLD, _HELPER_NEW = lldap_env(6)
_PREPARE_OLD, _PREPARE_NEW = lldap_env(10)
_TAILSCALE = "ansible/roles/tailscale_node"
_FORWARDING = "net.ipv6.conf.all.forwarding"

EDITS: tuple[Edit, ...] = (
    Edit(
        "docker/lldap/configs/env.j2",
        "LLDAP_JWT_SECRET={{ lldap_jwt_secret }}\n",
        "LLDAP_JWT_SECRET={{ lldap_jwt_secret }}\n" + LLDAP_HOSTS,
        ("step_ca_cert",),
        LLDAP,
    ),
    Edit("ansible/roles/molecule_helpers/tasks/start_lldap_test_target.yaml", _HELPER_OLD, _HELPER_NEW, ("lldap_bootstrap", "tinyauth"), LLDAP),
    Edit("ansible/roles/tinyauth_ca_trust/molecule/default/prepare.yml", _PREPARE_OLD, _PREPARE_NEW, ("tinyauth_ca_trust",), LLDAP),
    # Not the proxy's DISABLE_IPV6: the scenario asserts the proxy sets no environment, since the rules file alone configures it.
    Edit("ansible/roles/backup_agent/files/docker-api-rules.cfg", "    bind ${BIND_CONFIG}\n", "    bind *:2375\n", ("backup_agent",), PROXY),
    Edit(f"{_TAILSCALE}/tasks/forwarding.yaml", f"      {_FORWARDING} = 1\n", "", ("tailscale_node",), SYSCTL),
    Edit(f"{_TAILSCALE}/handlers/main.yaml", f" {_FORWARDING}=0", "", ("tailscale_node",), SYSCTL),
    Edit(f"{_TAILSCALE}/molecule/client_node/prepare.yml", f"          {_FORWARDING} = 1\n", "", ("tailscale_node",), SYSCTL),
    Edit(f"{_TAILSCALE}/molecule/client_node/prepare.yml", f" {_FORWARDING}=1", "", ("tailscale_node",), SYSCTL),
    Edit(
        f"{_TAILSCALE}/molecule/client_node/verify.yml",
        f"sysctl -n net.ipv4.ip_forward {_FORWARDING}",
        "sysctl -n net.ipv4.ip_forward",
        ("tailscale_node",),
        SYSCTL,
    ),
    Edit(f"{_TAILSCALE}/molecule/client_node/verify.yml", "stdout_lines == ['0', '0']", "stdout_lines == ['0']", ("tailscale_node",), SYSCTL),
    Edit(f"{_TAILSCALE}/molecule/default/verify.yml", f"        - {_FORWARDING}\n", "", ("tailscale_node",), SYSCTL),
    Edit(f"{_TAILSCALE}/molecule/default/verify.yml", f"\\n{_FORWARDING} = 1", "", ("tailscale_node",), SYSCTL),
    Edit(f"{_TAILSCALE}/molecule/default/verify.yml", "list == ['1', '1']", "list == ['1']", ("tailscale_node",), SYSCTL),
)


def needed(roles: Sequence[str]) -> list[Edit]:
    """The edits for the roles a run names, or every edit when it names none."""
    return [edit for edit in EDITS if not roles or set(roles) & set(edit.roles)]


def apply(root: Path, roles: Sequence[str]) -> list[Edit]:
    """Make the edits `roles` need in the tree at `root`. One that does not find its text once changes nothing and says which file to update."""
    chosen = needed(roles)
    texts: dict[Path, str] = {}
    for edit in chosen:
        path = root / edit.path
        text = texts.get(path)
        if text is None:
            text = path.read_text()
        found = text.count(edit.old)
        if found != 1:
            raise RuntimeError(f"{edit.path}: expected its text to occur once, found {found}; update cloud_session/ipv6.py ({edit.why})")
        texts[path] = text.replace(edit.old, edit.new)
    for path, text in texts.items():
        path.write_text(text)
    return chosen
