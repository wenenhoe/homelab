from __future__ import annotations

import pytest
import requests
from _responses import response
from land_from_vm import device_flow
from land_from_vm.device_flow import DeviceFlowError, Grant

GRANT = Grant("dev-code", "ABCD-1234", "https://github.com/login/device", interval=5, expires_in=900)


def test_the_grant_is_read_from_githubs_answer(http_session: requests.Session) -> None:
    http_session.post.return_value = response(
        200, {"device_code": "dev-code", "user_code": "ABCD-1234", "verification_uri": "https://github.com/login/device", "interval": 5, "expires_in": 900}
    )

    assert device_flow.request_grant(http_session, "Iv1.abc") == GRANT
    http_session.post.assert_called_once_with(
        "https://github.com/login/device/code", data={"client_id": "Iv1.abc"}, headers={"Accept": "application/json"}, timeout=30
    )


def test_a_client_id_github_does_not_know_is_reported_with_its_reason(http_session: requests.Session) -> None:
    http_session.post.return_value = response(404, {"error": "Not Found", "error_description": "no such app"})

    with pytest.raises(DeviceFlowError, match=r"no device code \(404\): no such app"):
        device_flow.request_grant(http_session, "nope")


def test_polling_waits_through_pending_and_slow_down_and_returns_only_the_access_token(http_session: requests.Session) -> None:
    http_session.post.side_effect = [
        response(200, {"error": "authorization_pending"}),
        response(200, {"error": "slow_down", "interval": 12}),
        response(200, {"access_token": "ghu_token", "refresh_token": "ghr_refresh", "expires_in": 28800}),
    ]
    sleeps: list[float] = []

    token = device_flow.wait_for_token(http_session, "Iv1.abc", GRANT, sleep=sleeps.append, clock=lambda: 0.0)

    assert token == "ghu_token"
    assert sleeps == [5, 5, 12]
    assert http_session.post.call_args.kwargs["data"] == {
        "client_id": "Iv1.abc",
        "device_code": "dev-code",
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
    }


@pytest.mark.parametrize(
    ("body", "message"),
    [
        pytest.param({"error": "access_denied", "error_description": "refused by the user"}, "the approval failed: refused by the user", id="denied"),
        pytest.param({"error": "expired_token"}, "the approval failed: expired_token", id="expired-by-github"),
        pytest.param({"unexpected": True}, r"the approval failed: \{'unexpected': True\}", id="no-token-no-error"),
    ],
)
def test_an_answer_that_is_not_a_token_or_a_wait_ends_the_flow(http_session: requests.Session, body: dict, message: str) -> None:
    http_session.post.return_value = response(200, body)

    with pytest.raises(DeviceFlowError, match=message):
        device_flow.wait_for_token(http_session, "Iv1.abc", GRANT, sleep=lambda _seconds: None, clock=lambda: 0.0)


def test_a_code_that_is_never_approved_expires_here_too(http_session: requests.Session) -> None:
    http_session.post.return_value = response(200, {"error": "authorization_pending"})
    times = iter([0.0, 1.0, 2.0, 901.0])

    with pytest.raises(DeviceFlowError, match="expired before it was approved"):
        device_flow.wait_for_token(http_session, "Iv1.abc", GRANT, sleep=lambda _seconds: None, clock=lambda: next(times))

    assert http_session.post.call_count == 2
