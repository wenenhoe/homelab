"""The fetch guard: which fetches the host list lets through, and that unreadable input is refused."""

from __future__ import annotations

import json
from typing import Any

import pytest
from cloud_session import fetch_guard

HOSTS = {"docs.docker.com": "/", "www.backblaze.com": "/docs/"}


def event(url: str, agent_type: str | None = "vendor-docs") -> str:
    body: dict[str, Any] = {"tool_name": "WebFetch", "tool_input": {"url": url, "prompt": "x"}}
    if agent_type is not None:
        body["agent_type"] = agent_type
    return json.dumps(body)


def reason(raw: str) -> str | None:
    return fetch_guard.decide(raw, HOSTS)["hookSpecificOutput"].get("permissionDecisionReason")


def decision(raw: str) -> str:
    return fetch_guard.decide(raw, HOSTS)["hookSpecificOutput"]["permissionDecision"]


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("https://docs.docker.com/engine/daemon/live-restore/", id="listed host"),
        pytest.param("https://DOCS.DOCKER.COM./engine/", id="case and trailing dot"),
        pytest.param("https://www.backblaze.com/docs/cloud-storage", id="listed path"),
    ],
)
def test_a_listed_page_is_allowed(url: str) -> None:
    assert decision(event(url)) == "allow"


@pytest.mark.parametrize(
    ("url", "why"),
    [
        pytest.param("https://github.com/x/y", "not on the fetch host list", id="unlisted host"),
        pytest.param("https://docs.docker.com.evil.example/", "not on the fetch host list", id="suffix of a listed host"),
        pytest.param("https://evil.example/https://docs.docker.com/", "not on the fetch host list", id="listed host in the path"),
        pytest.param("http://docs.docker.com/", "not https", id="plain http"),
        pytest.param("https://docs.docker.com/?q=secret", "query string", id="query string"),
        pytest.param("https://docs.docker.com/#frag", "query string or a fragment", id="fragment"),
        pytest.param("https://user:pw@docs.docker.com/", "credentials or a port", id="credentials"),
        pytest.param("https://docs.docker.com:8443/", "credentials or a port", id="port"),
        pytest.param("https://169.254.169.254/latest/", "address literal", id="address literal"),
        pytest.param("https://www.backblaze.com/pricing", "listed only under /docs/", id="path outside the prefix"),
        pytest.param("https://www.backblaze.com/docs/../pricing", "dot segments", id="dot segments"),
        pytest.param("https://www.backblaze.com/docs/%2e%2e/pricing", "dot segments", id="encoded dot segments"),
    ],
)
def test_a_page_off_the_list_is_refused(url: str, why: str) -> None:
    assert (decision(event(url)), why in (reason(event(url)) or "")) == ("deny", True)


@pytest.mark.parametrize("agent_type", [None, "web-fetch", "repo-reader"])
def test_only_the_vendor_docs_subagent_fetches(agent_type: str | None) -> None:
    assert decision(event("https://docs.docker.com/", agent_type)) == "deny"


@pytest.mark.parametrize(
    "raw", ["", "not json", "[]", json.dumps({"agent_type": "vendor-docs"}), json.dumps({"agent_type": "vendor-docs", "tool_input": {"url": 3}})]
)
def test_input_it_cannot_read_is_refused(raw: str) -> None:
    assert decision(raw) == "deny"


def test_an_empty_host_list_refuses_everything() -> None:
    assert fetch_guard.decide(event("https://docs.docker.com/"), {})["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_the_committed_list_is_read_into_hosts_and_prefixes() -> None:
    hosts = fetch_guard.load_hosts()

    assert (hosts["docs.docker.com"], hosts["www.backblaze.com"]) == ("/", "/docs/")
