from __future__ import annotations

from unittest.mock import create_autospec

import paramiko
import pytest
from google.api_core import exceptions as gexc
from google.api_core.extended_operation import ExtendedOperation
from google.auth.credentials import Credentials
from google.cloud import compute_v1
from vm_lifecycle import google_cloud, ssh
from vm_lifecycle.google_cloud import GoogleVmProvider
from vm_lifecycle.provider import CommandResult, Vm, VmError, VmRequest

KEY = paramiko.RSAKey.generate(1024)
REQUEST = VmRequest("vm-1", "operator", KEY, startup_script="#!/bin/bash\ntrue\n", ready_command="test -f /ready")


def operation(error: Exception | None = None) -> ExtendedOperation:
    fake = create_autospec(ExtendedOperation, instance=True)
    if error:
        fake.result.side_effect = error
    return fake


def instance_at(address: str) -> compute_v1.Instance:
    return compute_v1.Instance(network_interfaces=[compute_v1.NetworkInterface(access_configs=[compute_v1.AccessConfig(nat_i_p=address)])])


@pytest.fixture
def client() -> compute_v1.InstancesClient:
    fake = create_autospec(compute_v1.InstancesClient, instance=True)
    fake.insert.return_value = operation()
    fake.get.return_value = instance_at("203.0.113.5")
    fake.delete.return_value = operation()
    return fake


def provider(
    client: compute_v1.InstancesClient, zones: tuple[str, ...] = ("zone-a", "zone-b"), machines: tuple[str, ...] = ("e2-micro", "e2-small")
) -> GoogleVmProvider:
    return GoogleVmProvider("proj", create_autospec(Credentials, instance=True), zones, machines, client=client)


def test_the_vm_is_created_in_the_first_zone_with_the_key_and_script_and_no_service_account(client: compute_v1.InstancesClient) -> None:
    vm = provider(client).create(REQUEST)

    assert vm == Vm("vm-1", "203.0.113.5", "operator", KEY, "zone-a", "test -f /ready")
    client.insert.assert_called_once()
    assert client.insert.call_args.kwargs["project"] == "proj"
    assert client.insert.call_args.kwargs["zone"] == "zone-a"
    sent = client.insert.call_args.kwargs["instance_resource"]
    metadata = {item.key: item.value for item in sent.metadata.items}
    assert metadata == {"ssh-keys": f"operator:ssh-rsa {KEY.get_base64()} vm-1", "startup-script": "#!/bin/bash\ntrue\n"}
    assert sent.machine_type == "zones/zone-a/machineTypes/e2-micro"
    assert list(sent.service_accounts) == []
    client.get.assert_called_once_with(project="proj", zone="zone-a", instance="vm-1")


def test_no_startup_script_item_is_sent_when_none_was_asked_for(client: compute_v1.InstancesClient) -> None:
    provider(client).create(VmRequest("vm-1", "operator", KEY))

    sent = client.insert.call_args.kwargs["instance_resource"]
    assert [item.key for item in sent.metadata.items] == ["ssh-keys"]


def test_a_zone_that_cannot_serve_the_request_is_skipped_for_the_next(client: compute_v1.InstancesClient) -> None:
    client.insert.side_effect = [operation(gexc.ServiceUnavailable("ZONE_RESOURCE_POOL_EXHAUSTED")), operation()]

    vm = provider(client).create(REQUEST)

    assert vm.zone == "zone-b"
    assert [c.kwargs["zone"] for c in client.insert.call_args_list] == ["zone-a", "zone-b"]


def test_the_next_machine_type_is_tried_once_every_zone_failed_for_the_first(client: compute_v1.InstancesClient) -> None:
    client.insert.side_effect = [operation(gexc.ServiceUnavailable("full")), operation(gexc.ServiceUnavailable("full")), operation()]

    vm = provider(client).create(REQUEST)

    sent = client.insert.call_args.kwargs["instance_resource"]
    assert (vm.zone, sent.machine_type) == ("zone-a", "zones/zone-a/machineTypes/e2-small")


def test_every_zone_failing_raises_with_each_reason(client: compute_v1.InstancesClient) -> None:
    client.insert.side_effect = lambda **_: operation(gexc.ServiceUnavailable("pool exhausted\nmore detail"))

    with pytest.raises(
        VmError, match=r"no zone could create the VM:\ne2-micro in zone-a: .*pool exhausted\ne2-micro in zone-b.*\ne2-small in zone-a.*\ne2-small in zone-b"
    ):
        provider(client).create(REQUEST)

    assert client.insert.call_count == 4


@pytest.mark.parametrize(
    "error", [gexc.Forbidden("no permission"), gexc.Unauthorized("expired"), gexc.BadRequest("bad field")], ids=["forbidden", "unauthorized", "bad-request"]
)
def test_a_request_the_account_may_not_make_stops_at_once(client: compute_v1.InstancesClient, error: Exception) -> None:
    client.insert.side_effect = [operation(error)]

    with pytest.raises(VmError, match=f"e2-micro in zone-a: .*{error.message}"):
        provider(client).create(REQUEST)

    assert client.insert.call_count == 1


def test_destroy_deletes_the_instance_in_its_zone(client: compute_v1.InstancesClient) -> None:
    vm = Vm("vm-1", "203.0.113.5", "operator", KEY, "zone-b", "true")

    provider(client).destroy(vm)

    client.delete.assert_called_once_with(project="proj", zone="zone-b", instance="vm-1")
    client.delete.return_value.result.assert_called_once_with(timeout=google_cloud.OPERATION_TIMEOUT)


def test_destroying_a_vm_that_is_already_gone_is_not_an_error(client: compute_v1.InstancesClient) -> None:
    client.delete.return_value = operation(gexc.NotFound("gone"))

    provider(client).destroy(Vm("vm-1", "203.0.113.5", "operator", KEY, "zone-a", "true"))

    client.delete.assert_called_once_with(project="proj", zone="zone-a", instance="vm-1")


def test_a_delete_that_fails_says_which_vm_to_delete_by_hand(client: compute_v1.InstancesClient) -> None:
    client.delete.return_value = operation(gexc.InternalServerError("backend error"))

    with pytest.raises(VmError, match=r"vm-1 was not deleted .*backend error.*delete it in zone-a by hand"):
        provider(client).destroy(Vm("vm-1", "203.0.113.5", "operator", KEY, "zone-a", "true"))


def test_wait_and_run_go_over_ssh_to_the_vm(client: compute_v1.InstancesClient, monkeypatch: pytest.MonkeyPatch) -> None:
    waiting = create_autospec(ssh.wait_until_ready)
    running = create_autospec(ssh.run, return_value=CommandResult(0, "out", ""))
    monkeypatch.setattr(ssh, "wait_until_ready", waiting)
    monkeypatch.setattr(ssh, "run", running)
    vm = Vm("vm-1", "203.0.113.5", "operator", KEY, "zone-a", "test -f /ready")

    provider(client).wait(vm, attempts=7, interval=2.0)
    result = provider(client).run(vm, "uname -a")

    waiting.assert_called_once()
    assert waiting.call_args.args == ("203.0.113.5", "operator", KEY, "test -f /ready", 7, 2.0)
    running.assert_called_once_with("203.0.113.5", "operator", KEY, "uname -a", stdin=None)
    assert result == CommandResult(0, "out", "")

    provider(client).run(vm, "cat > file", stdin=b"data")

    assert running.call_args.kwargs == {"stdin": b"data"}


def test_creating_and_deleting_report_each_step(client: compute_v1.InstancesClient, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    client.insert.side_effect = [operation(gexc.ServiceUnavailable("ZONE_RESOURCE_POOL_EXHAUSTED")), operation()]

    with caplog.at_level(logging.INFO, logger="vm_lifecycle"):
        vm = provider(client).create(REQUEST)
        provider(client).destroy(vm)

    assert [record.getMessage() for record in caplog.records] == [
        "creating vm-1: e2-micro in zone-a",
        "  e2-micro in zone-a: 503 ZONE_RESOURCE_POOL_EXHAUSTED",
        "creating vm-1: e2-micro in zone-b",
        "created vm-1 in zone-b at 203.0.113.5",
        "deleting vm-1 in zone-b",
        "deleted vm-1",
    ]
