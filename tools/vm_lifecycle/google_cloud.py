"""The VM seam on Google Compute Engine, over `google-cloud-compute`."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence

from google.api_core import exceptions as gexc
from google.auth.credentials import Credentials
from google.cloud import compute_v1

from vm_lifecycle import ssh
from vm_lifecycle.provider import CommandResult, Vm, VmError, VmRequest

LOG = logging.getLogger(__name__)
DEFAULT_ZONES = (
    "us-west1-a",
    "us-west1-b",
    "us-west1-c",
    "us-central1-a",
    "us-central1-b",
    "us-central1-c",
    "us-central1-f",
    "us-east1-b",
    "us-east1-c",
    "us-east1-d",
)
IMAGE = "projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-amd64"
OPERATION_TIMEOUT = 300
# A request the zone cannot serve (no capacity, a busy pool) is tried in the next zone; one the account may not make, or that is malformed, is not.
FATAL = (gexc.Forbidden, gexc.Unauthorized, gexc.BadRequest)


class GoogleVmProvider:
    def __init__(
        self,
        project: str,
        credentials: Credentials,
        zones: Sequence[str],
        machine_types: Sequence[str],
        disk_gb: int = 10,
        client: compute_v1.InstancesClient | None = None,
    ) -> None:
        self.project = project
        self.zones = tuple(zones)
        self.machine_types = tuple(machine_types)
        self.disk_gb = disk_gb
        self.client = client or compute_v1.InstancesClient(credentials=credentials)

    def _instance(self, request: VmRequest, zone: str, machine_type: str) -> compute_v1.Instance:
        items = [compute_v1.Items(key="ssh-keys", value=f"{request.user}:{ssh.public_line(request.key, request.name)}")]
        if request.startup_script:
            items.append(compute_v1.Items(key="startup-script", value=request.startup_script))
        # No `service_accounts`: the VM carries no identity of its own, so nothing on it can reach the project.
        return compute_v1.Instance(
            name=request.name,
            machine_type=f"zones/{zone}/machineTypes/{machine_type}",
            disks=[
                compute_v1.AttachedDisk(
                    boot=True,
                    auto_delete=True,
                    initialize_params=compute_v1.AttachedDiskInitializeParams(
                        source_image=IMAGE, disk_size_gb=self.disk_gb, disk_type=f"zones/{zone}/diskTypes/pd-standard"
                    ),
                )
            ],
            network_interfaces=[
                compute_v1.NetworkInterface(
                    network="global/networks/default",
                    access_configs=[compute_v1.AccessConfig(name="External NAT", type_="ONE_TO_ONE_NAT")],
                )
            ],
            metadata=compute_v1.Metadata(items=items),
        )

    def create(self, request: VmRequest) -> Vm:
        failures: list[str] = []
        for machine_type in self.machine_types:
            for zone in self.zones:
                LOG.info("creating %s: %s in %s", request.name, machine_type, zone)
                try:
                    self.client.insert(project=self.project, zone=zone, instance_resource=self._instance(request, zone, machine_type)).result(
                        timeout=OPERATION_TIMEOUT
                    )
                except FATAL as error:
                    raise VmError(f"{machine_type} in {zone}: {error}") from error
                except gexc.GoogleAPICallError as error:
                    failures.append(f"{machine_type} in {zone}: {str(error).splitlines()[0][:160]}")
                    LOG.info("  %s", failures[-1])
                    continue
                instance = self.client.get(project=self.project, zone=zone, instance=request.name)
                LOG.info("created %s in %s at %s", request.name, zone, instance.network_interfaces[0].access_configs[0].nat_i_p)
                return Vm(request.name, instance.network_interfaces[0].access_configs[0].nat_i_p, request.user, request.key, zone, request.ready_command)
        raise VmError("no zone could create the VM:\n" + "\n".join(failures))

    def wait(self, vm: Vm, attempts: int = 60, interval: float = 10.0) -> None:
        ssh.wait_until_ready(vm.host, vm.user, vm.key, vm.ready_command, attempts, interval, sleep=time.sleep)

    def run(self, vm: Vm, command: str, stdin: bytes | None = None) -> CommandResult:
        return ssh.run(vm.host, vm.user, vm.key, command, stdin=stdin)

    def destroy(self, vm: Vm) -> None:
        LOG.info("deleting %s in %s", vm.name, vm.zone)
        try:
            self.client.delete(project=self.project, zone=vm.zone, instance=vm.name).result(timeout=OPERATION_TIMEOUT)
        except gexc.NotFound:
            return
        except gexc.GoogleAPICallError as error:
            raise VmError(f"{vm.name} was not deleted ({error}); delete it in {vm.zone} by hand") from error
        LOG.info("deleted %s", vm.name)
