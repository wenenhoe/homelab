"""python3 -m cloud_session.apt_proxy [off]

A caching proxy for the apt traffic of the containers a cloud session runs, so the Ubuntu archive is fetched once and not once for every
scenario container. The archive's sources are plain HTTP on port 80, so a Squid in intercept mode on the session's machine and one
`iptables` redirect take it without a change to any image, scenario or Molecule file. HTTPS (Docker's and Tailscale's apt repositories,
GitHub downloads) is never seen by it. `apt` verifies the archive's signatures, so what the proxy stores cannot be altered.

The redirect is removed whenever the proxy does not answer, since port 80 would otherwise lead every container to a dead listener.
`off` removes the redirect and the container.

Standard library only: it runs on the machine's own python3 (cloud_session/prepare.py).
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

# Not a floating tag: the digest is Renovate's to move (.github/renovate.json5).
SQUID_IMAGE = "ubuntu/squid:latest@sha256:6a097f68bae708cedbabd6188d68c7e2e7a38cedd05a176e1cc0ba29e3bbe029"
CONFIG = Path(__file__).with_name("apt_proxy.squid.conf")
CONTAINER = "apt-proxy"
VOLUME = "apt-proxy-cache"
PROBE_PORT = 3128
INTERCEPT_PORT = 3129
CHAIN = "APTPROXY"
# Where Docker's networks take their addresses from: the containers' traffic leaves from these.
SOURCES = ("172.16.0.0/12", "192.168.0.0/16")
# Traffic to these stays as it is, so containers still reach each other and the machine's own services on port 80.
PRIVATE = ("10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16")
READY_SECONDS = 30
COMMAND_SECONDS = 120


def _run(*command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=COMMAND_SECONDS)


def _iptables(*arguments: str) -> subprocess.CompletedProcess[str]:
    return _run("iptables", "-t", "nat", *arguments)


def _jump(source: str) -> list[str]:
    return ["PREROUTING", "-s", source, "-p", "tcp", "--dport", "80", "-j", CHAIN]


def listening(port: int = PROBE_PORT) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def ensure_container() -> str:
    state = _run("docker", "inspect", "--format", "{{.State.Running}}", CONTAINER)
    if state.returncode == 0 and state.stdout.strip() == "true":
        return f"{CONTAINER} was already running"
    if state.returncode == 0:
        started = _run("docker", "start", CONTAINER)
        if started.returncode != 0:
            raise RuntimeError(f"docker start {CONTAINER} failed: {started.stderr.strip()}")
        return f"{CONTAINER} started"
    created = _run(
        "docker", "run", "--detach", "--name", CONTAINER, "--restart", "unless-stopped", "--network", "host",
        "--volume", f"{CONFIG}:/etc/squid/squid.conf:ro", "--volume", f"{VOLUME}:/var/spool/squid", SQUID_IMAGE,
    )  # fmt: skip
    if created.returncode != 0:
        raise RuntimeError(f"could not start {CONTAINER}: {created.stderr.strip() or created.stdout.strip()}")
    return f"{CONTAINER} created"


def redirect_on() -> None:
    """Send the containers' port-80 traffic to public addresses to the proxy; idempotent."""
    if _iptables("-N", CHAIN).returncode != 0:
        _iptables("-F", CHAIN)
    for network in PRIVATE:
        _iptables("-A", CHAIN, "-d", network, "-j", "RETURN")
    added = _iptables("-A", CHAIN, "-p", "tcp", "--dport", "80", "-j", "REDIRECT", "--to-ports", str(INTERCEPT_PORT))
    if added.returncode != 0:
        raise RuntimeError(f"iptables refused the redirect: {added.stderr.strip()}")
    for source in SOURCES:
        if _iptables("-C", *_jump(source)).returncode != 0:
            inserted = _iptables("-I", *_jump(source))
            if inserted.returncode != 0:
                raise RuntimeError(f"iptables refused the jump from {source}: {inserted.stderr.strip()}")


def redirect_off() -> None:
    for source in SOURCES:
        while _iptables("-C", *_jump(source)).returncode == 0:
            if _iptables("-D", *_jump(source)).returncode != 0:
                break
    _iptables("-F", CHAIN)
    _iptables("-X", CHAIN)


def start() -> str:
    """The proxy running and the redirect in place, or the redirect gone and a RuntimeError saying why."""
    if _run("docker", "info").returncode != 0:
        return "no Docker daemon answers: the apt proxy was not started"
    ready = False
    try:
        outcome = ensure_container()
        deadline = time.monotonic() + READY_SECONDS
        while not listening() and time.monotonic() < deadline:
            time.sleep(1)
        if not listening():
            raise RuntimeError(f"{CONTAINER} does not answer on port {PROBE_PORT}")
        redirect_on()
        ready = True
    finally:
        if not ready:
            redirect_off()
    return f"{outcome}; apt traffic from the containers goes through it"


def stop() -> str:
    redirect_off()
    _run("docker", "rm", "--force", CONTAINER)
    return f"{CONTAINER} removed and the redirect with it (its cache is in the {VOLUME} volume)"


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments not in ([], ["off"]):
        print("usage: python3 -m cloud_session.apt_proxy [off]", file=sys.stderr)
        return 2
    try:
        print(stop() if arguments else start())
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
