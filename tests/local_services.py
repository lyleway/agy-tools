"""Services on free local ports that answer a first message in a scripted way.

They stand in for the proxy clients (and for the things that are not proxies) the proxy search
talks to, so the search is tested against real sockets and never against the user's machine.
"""

from __future__ import annotations

import contextlib
import socket
import socketserver
import threading
from collections.abc import Callable, Iterator

Behaviour = Callable[[socket.socket], None]

HTTP_PROXY_REPLY = b"HTTP/1.1 200 Connection established\r\n\r\n"
SOCKS5_REPLY = b"\x05\x00"


def answer(reply: bytes) -> Behaviour:
    """Read the first message and send `reply` back."""

    def behave(conn: socket.socket) -> None:
        conn.recv(1024)
        conn.sendall(reply)

    return behave


def silent(conn: socket.socket) -> None:
    """Read the first message and never answer."""
    conn.recv(1024)
    threading.Event().wait(2)


def banner(conn: socket.socket) -> None:
    """Speak first, like an SSH server."""
    conn.sendall(b"SSH-2.0-OpenSSH_9.0\r\n")
    threading.Event().wait(2)


@contextlib.contextmanager
def listening(behave: Behaviour) -> Iterator[int]:
    """The free local port of a service that handles each connection with `behave`."""

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            with contextlib.suppress(OSError):
                behave(self.request)

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        # A short poll keeps `shutdown` from waiting out the default half second.
        threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        try:
            yield int(server.server_address[1])
        finally:
            server.shutdown()


def closed_port() -> int:
    """A local port nothing listens on."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
