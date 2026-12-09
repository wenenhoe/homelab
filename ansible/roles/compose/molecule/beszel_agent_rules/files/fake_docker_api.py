"""A stand-in Docker API socket: answers like a daemon with one container and logs what reached it.

usage: fake_docker_api.py SOCKET_PATH LOG_PATH CONTAINER_ID

Each request is appended to LOG_PATH as one JSON line, [method, raw request target], before
the response is sent, so a reader that has seen the response sees the line. The version has a
release number, the container list holds the one container, its stats call answers with a
stats object, and every other request gets an empty object.
"""

import json
import os
import socketserver
import sys
from http.server import BaseHTTPRequestHandler

SOCKET_PATH, LOG_PATH, CONTAINER_ID = sys.argv[1:4]

CONTAINER = {
    "Id": CONTAINER_ID,
    "Names": ["/web"],
    "Image": "web:1",
    "ImageID": "sha256:" + "0" * 64,
    "Command": "web",
    "Created": 1700000000,
    "Ports": [],
    "Labels": {},
    "State": "running",
    "Status": "Up 5 minutes",
    "HostConfig": {"NetworkMode": "default"},
    "NetworkSettings": {"Networks": {}},
    "Mounts": [],
}
STATS = {
    "read": "2026-01-01T00:00:00Z",
    "preread": "2026-01-01T00:00:00Z",
    "cpu_stats": {"cpu_usage": {"total_usage": 2000, "usage_in_kernelmode": 0, "usage_in_usermode": 2000}, "system_cpu_usage": 20000, "online_cpus": 1},
    "precpu_stats": {"cpu_usage": {"total_usage": 1000, "usage_in_kernelmode": 0, "usage_in_usermode": 1000}, "system_cpu_usage": 10000, "online_cpus": 1},
    "memory_stats": {"usage": 4194304, "limit": 1073741824, "stats": {"inactive_file": 0}},
    "networks": {"eth0": {"rx_bytes": 100, "tx_bytes": 200}},
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle_any(self):
        with open(LOG_PATH, "a") as log:
            log.write(json.dumps([self.command, self.path]) + "\n")
        path = self.path.split("?")[0]
        if path == "/containers/json":
            body = json.dumps([CONTAINER]).encode()
        elif path == f"/containers/{CONTAINER_ID[:12]}/stats":
            body = json.dumps(STATS).encode()
        elif path == "/version":
            body = json.dumps({"Version": "28.0.0", "ApiVersion": "1.48"}).encode()
        else:
            body = b"{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = handle_any

    def log_message(self, *args):
        pass

    def address_string(self):
        return "unix"


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


# Created world-connectable, so the proxy can reach it whichever user its image runs as.
os.umask(0)
open(LOG_PATH, "a").close()
with Server(SOCKET_PATH, Handler) as server:
    server.serve_forever()
