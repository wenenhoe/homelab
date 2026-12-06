"""The Caddyfile template: which routes get forward auth and which are limited to read methods."""

from __future__ import annotations

from pathlib import Path

import jinja2
import pytest

TEMPLATE = Path(__file__).resolve().parents[4] / "ansible" / "roles" / "caddy" / "templates" / "Caddyfile.j2"
FORWARD_AUTH = "import tinyauth_forwarder *"
READ_ONLY = "Method Not Allowed"


def render(route: dict[str, object]) -> str:
    app = {"name": "web", "routes": {"default": {"host": "web", "upstream": "web:80", **route}}}
    env = jinja2.Environment(autoescape=False, trim_blocks=True, lstrip_blocks=True)  # noqa: S701 - a Caddyfile, not HTML
    variables = {"caddy_local_certs": True, "tinyauth_host": "auth", "lan_domain": "lab.test", "caddy_domain": "lab.test", "resolved_apps": [app]}
    return env.from_string(TEMPLATE.read_text()).render(**variables)


def route_block(text: str) -> str:
    start = text.index("handle @web {")
    return text[start : text.index("\n    }\n", start)]


def test_a_route_with_no_auth_key_is_behind_forward_auth() -> None:
    assert FORWARD_AUTH in route_block(render({}))


def test_a_route_with_auth_true_is_behind_forward_auth() -> None:
    assert FORWARD_AUTH in route_block(render({"auth": True}))


def test_only_an_explicit_false_opts_a_route_out_of_forward_auth() -> None:
    assert FORWARD_AUTH not in route_block(render({"auth": False}))


@pytest.mark.parametrize("value", ["", None, 0, "false", "no"], ids=["empty", "null", "zero", "quoted-false", "quoted-no"])
def test_any_other_auth_value_keeps_forward_auth(value: object) -> None:
    assert FORWARD_AUTH in route_block(render({"auth": value}))


def test_a_route_without_read_only_accepts_every_method() -> None:
    assert READ_ONLY not in render({})


def test_a_read_only_false_accepts_every_method() -> None:
    assert READ_ONLY not in render({"read_only": False})


@pytest.mark.parametrize("value", [True, "", "yes", 1], ids=["true", "empty", "quoted-yes", "one"])
def test_any_read_only_value_other_than_false_limits_the_route_to_read_methods(value: object) -> None:
    assert READ_ONLY in render({"read_only": value})


STRIP = "import strip_tinyauth_cookie"


def test_an_app_route_strips_the_tinyauth_cookie_before_proxying() -> None:
    assert STRIP in route_block(render({}))


def test_a_route_with_auth_off_still_strips_the_tinyauth_cookie() -> None:
    assert STRIP in route_block(render({"auth": False}))


def render_tinyauth(**extra: object) -> str:
    app = {"name": "tinyauth", "upstream": "tinyauth:3000"}
    env = jinja2.Environment(autoescape=False, trim_blocks=True, lstrip_blocks=True)  # noqa: S701 - a Caddyfile, not HTML
    variables = {"caddy_local_certs": True, "tinyauth_host": "auth", "lan_domain": "lab.test", "caddy_domain": "lab.test", "resolved_apps": [app], **extra}
    return env.from_string(TEMPLATE.read_text()).render(**variables)


def tinyauth_block(text: str) -> str:
    start = text.index("*.lab.test {")
    return text[start : text.index("\n}\n", start)]


def test_the_tinyauth_host_keeps_its_cookie() -> None:
    assert STRIP not in tinyauth_block(render_tinyauth())


def test_the_tinyauth_host_is_one_handle_of_a_wildcard_block_that_refuses_every_other_name() -> None:
    text = render_tinyauth()
    block = tinyauth_block(text)

    assert "@auth host auth.lab.test" in block
    assert "reverse_proxy tinyauth:3000" in block
    assert 'respond "Access Denied" 403' in block
    assert "\nauth.lab.test {" not in text


def test_the_acme_issuer_waits_before_it_checks_the_challenge_record() -> None:
    text = render_tinyauth(caddy_local_certs=False, letsencrypt_email="ops@lab.test", caddy_dns_resolvers=["192.0.2.1"])
    issuer = text[text.index("cert_issuer acme {") : text.index("\n    }\n", text.index("cert_issuer acme {"))]

    assert "propagation_delay 30s" in issuer


def test_the_acme_issuer_asks_the_resolvers_the_variable_names_and_no_others() -> None:
    text = render_tinyauth(caddy_local_certs=False, letsencrypt_email="ops@lab.test", caddy_dns_resolvers=["192.0.2.1", "192.0.2.2"])

    assert "        resolvers 192.0.2.1 192.0.2.2\n" in text
    assert "1.1.1.1" not in text
