"""The seam: what a caller asks of a VM provider, and what it gets back.

Nothing here names a cloud, a repository or what the VM is for.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol

import paramiko


class VmError(Exception):
    """A VM could not be created, reached or destroyed."""


@dataclass(frozen=True)
class VmRequest:
    """One VM. `key` is the ssh key generated for this run; its public half is placed on the VM and nothing else holds it."""

    name: str
    user: str
    key: paramiko.PKey
    startup_script: str = ""
    # Run over ssh until it exits 0; the VM counts as ready then, not when ssh first answers.
    ready_command: str = "true"


@dataclass(frozen=True)
class Vm:
    name: str
    host: str
    user: str
    key: paramiko.PKey
    zone: str
    ready_command: str


@dataclass(frozen=True)
class CommandResult:
    status: int
    stdout: str
    stderr: str


class VmProvider(Protocol):
    def create(self, request: VmRequest) -> Vm: ...

    def wait(self, vm: Vm, attempts: int = 60, interval: float = 10.0) -> None: ...

    def run(self, vm: Vm, command: str, stdin: bytes | None = None) -> CommandResult: ...

    def destroy(self, vm: Vm) -> None: ...


@contextmanager
def built_vm(provider: VmProvider, request: VmRequest) -> Iterator[Vm]:
    """Create the VM, wait until it is ready, and destroy it on the way out, whatever happened in between."""
    vm = provider.create(request)
    try:
        provider.wait(vm)
        yield vm
    finally:
        provider.destroy(vm)
