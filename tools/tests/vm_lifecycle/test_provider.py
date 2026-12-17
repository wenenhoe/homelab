from __future__ import annotations

from unittest.mock import create_autospec

import paramiko
import pytest
from vm_lifecycle.provider import Vm, VmError, VmProvider, VmRequest, built_vm

KEY = paramiko.RSAKey.generate(1024)
REQUEST = VmRequest("vm-1", "operator", KEY)
VM = Vm("vm-1", "203.0.113.5", "operator", KEY, "us-west1-a", "true")


def provider() -> VmProvider:
    fake = create_autospec(VmProvider, instance=True)
    fake.create.return_value = VM
    return fake


def test_the_vm_is_handed_over_ready_and_destroyed_after() -> None:
    fake = provider()

    with built_vm(fake, REQUEST) as vm:
        assert vm is VM
        fake.destroy.assert_not_called()

    fake.wait.assert_called_once_with(VM)
    fake.destroy.assert_called_once_with(VM)


def test_the_vm_is_destroyed_when_the_work_on_it_fails() -> None:
    fake = provider()

    with pytest.raises(RuntimeError, match="the command failed"), built_vm(fake, REQUEST):
        raise RuntimeError("the command failed")

    fake.destroy.assert_called_once_with(VM)


def test_the_vm_is_destroyed_when_it_never_becomes_ready() -> None:
    fake = provider()
    fake.wait.side_effect = VmError("not ready")

    with pytest.raises(VmError, match="not ready"), built_vm(fake, REQUEST):
        pytest.fail("the block must not run")

    fake.destroy.assert_called_once_with(VM)


def test_nothing_is_destroyed_when_the_vm_was_never_created() -> None:
    fake = provider()
    fake.create.side_effect = VmError("no zone")

    with pytest.raises(VmError, match="no zone"), built_vm(fake, REQUEST):
        pytest.fail("the block must not run")

    fake.destroy.assert_not_called()
