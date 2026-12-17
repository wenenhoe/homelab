"""A GitHub App's device flow: the user approves a code in a browser and the caller gets a user token that expires by itself."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import requests

GITHUB = "https://github.com"
GRANT_TYPE = "urn:ietf:params:oauth:grant-type:device_code"
TIMEOUT = 30


class DeviceFlowError(Exception):
    """The token was not issued: the code expired, the approval was refused, or GitHub did not answer as documented."""


@dataclass(frozen=True)
class Grant:
    device_code: str
    user_code: str
    verification_uri: str
    interval: int
    expires_in: int


def request_grant(session: requests.Session, client_id: str) -> Grant:
    response = session.post(f"{GITHUB}/login/device/code", data={"client_id": client_id}, headers={"Accept": "application/json"}, timeout=TIMEOUT)
    body = response.json()
    if response.status_code != 200 or "device_code" not in body:
        raise DeviceFlowError(f"GitHub gave no device code ({response.status_code}): {body.get('error_description') or body.get('error') or body}")
    return Grant(body["device_code"], body["user_code"], body["verification_uri"], int(body.get("interval", 5)), int(body.get("expires_in", 900)))


def wait_for_token(
    session: requests.Session,
    client_id: str,
    grant: Grant,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> str:
    """Poll until the code is approved and return the access token. The refresh token in the reply is not read, so nothing can renew it."""
    interval = grant.interval
    deadline = clock() + grant.expires_in
    while clock() < deadline:
        sleep(interval)
        response = session.post(
            f"{GITHUB}/login/oauth/access_token",
            data={"client_id": client_id, "device_code": grant.device_code, "grant_type": GRANT_TYPE},
            headers={"Accept": "application/json"},
            timeout=TIMEOUT,
        )
        body = response.json()
        error = body.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval = int(body.get("interval", interval + 5))
            continue
        if error or "access_token" not in body:
            raise DeviceFlowError(f"the approval failed: {body.get('error_description') or error or body}")
        return body["access_token"]
    raise DeviceFlowError("the code expired before it was approved")
