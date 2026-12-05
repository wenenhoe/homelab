"""The `PreToolUse` hook on `WebFetch`: only the `vendor-docs` subagent fetches, and only a page the host list names.

Provider permission rules match a host and cannot refuse the rest, so this decides each fetch against `.claude/fetch-hosts.json`
(docs/decisions/0122-where-coding-agent-work-is-built-and-tried/revision-002.md). Input it cannot read is refused.
A crash is not a refusal, so the hook's command in `.claude/settings.json` turns any failure into one.
"""

from __future__ import annotations

import ipaddress
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

HOSTS_FILE = Path(__file__).resolve().parents[2] / ".claude" / "fetch-hosts.json"
SUBAGENT = "vendor-docs"
# A named tuple: the formatter rewrites a parenthesised one in an `except` as the bare form, which the session's `python3` does not parse.
LIST_ERRORS = (OSError, ValueError, KeyError)


def load_hosts(path: Path = HOSTS_FILE) -> dict[str, str]:
    """Map each listed host to the path prefix it is held to ('/' when the whole host is listed)."""
    entries = json.loads(path.read_text())["hosts"]
    return {entry["host"].lower(): entry.get("path_prefix", "/") for entry in entries}


def refusal(event: dict[str, Any], hosts: dict[str, str]) -> str | None:
    """Why this fetch is refused, or None when the list allows it."""
    if event.get("agent_type") != SUBAGENT:
        return f"only the {SUBAGENT} subagent fetches pages"
    url = event.get("tool_input", {}).get("url")
    if not isinstance(url, str):
        return "the fetch has no URL"
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return "the URL does not parse"
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https":
        return "the URL is not https"
    if parts.username is not None or parts.password is not None or port is not None:
        return "the URL carries credentials or a port"
    if parts.query or parts.fragment:
        return "the URL has a query string or a fragment"
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return "the URL is an address literal"
    if "%" in parts.path or {".", ".."} & set(parts.path.split("/")):
        return "the path has dot segments or percent-encoding, which a server may resolve to another page"
    prefix = hosts.get(host)
    if prefix is None:
        return f"{host or 'no host'} is not on the fetch host list"
    if not (parts.path or "/").startswith(prefix):
        return f"{host} is listed only under {prefix}"
    return None


def decide(raw: str, hosts: dict[str, str]) -> dict[str, Any]:
    """The hook's JSON answer for one event."""
    try:
        event = json.loads(raw)
        reason = refusal(event, hosts) if isinstance(event, dict) else "the hook input is not an object"
    except ValueError:
        reason = "the hook input is not JSON"
    decision = {"permissionDecision": "deny", "permissionDecisionReason": reason} if reason else {"permissionDecision": "allow"}
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}


def main() -> int:
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        return 0
    try:
        hosts = load_hosts()
    except LIST_ERRORS:
        hosts = {}
    json.dump(decide(sys.stdin.read(), hosts), sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
