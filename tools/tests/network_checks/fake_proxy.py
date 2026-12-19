"""A listener that stands in for the egress proxy in the tunnel probe's tests."""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def proxy(allowed: set[str], seen: list[bytes] | None = None) -> Iterator[int]:
    """A TCP listener that answers a CONNECT with 200 for a name in `allowed` and 403 for any other, as a proxy does."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    server.settimeout(0.1)
    stop = threading.Event()

    def serve() -> None:
        while not stop.is_set():
            try:
                connection, _ = server.accept()
            except TimeoutError:
                continue
            with connection:
                request = connection.recv(4096)
                if seen is not None:
                    seen.append(request)
                host = request.split(b" ")[1].decode().rsplit(":", 1)[0]
                connection.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n" if host in allowed else b"HTTP/1.1 403 Forbidden\r\n\r\n")

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        yield server.getsockname()[1]
    finally:
        stop.set()
        thread.join()
        server.close()
