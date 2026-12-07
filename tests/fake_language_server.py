"""The Antigravity app's language server as a local HTTP server, so no test touches the real one.

It answers the requests `AppLink` makes in the shape the real server answers them, and follows the
app's login in `keychain` the way the real one does: only a `HasAuthToken` request makes it read
the login again.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agylib import _platform
from agylib.token_slot import email_of
from tests.support import app_login_of

CSRF_TOKEN = "csrf-secret"
SERVICE = "/exa.language_server_pb.LanguageServerService/"
RESET = "2026-12-08T00:00:00Z"


@dataclass
class Shown:
    """What the server reports for one account: the share left of each model and of each window."""

    # None is a model the server says nothing about.
    models: list[float | None] = field(default_factory=lambda: [1.0])
    windows: dict[str, float] = field(
        default_factory=lambda: {"gemini-weekly": 1.0, "gemini-5h": 1.0, "3p-weekly": 1.0}
    )

    def model_configs(self) -> list[dict[str, object]]:
        def info(share: float | None) -> dict[str, object]:
            if share is None:
                return {}
            # A share of zero is left out of the message; only when the quota returns is named.
            return (
                {"remainingFraction": share, "resetTime": RESET} if share else {"resetTime": RESET}
            )

        return [
            {"label": f"model {number}", "quotaInfo": info(share)}
            for number, share in enumerate(self.models)
        ]

    def summary(self) -> list[dict[str, object]]:
        buckets = [
            {"bucketId": name, "window": name.rsplit("-", 1)[-1], "remainingFraction": share}
            for name, share in self.windows.items()
        ]
        return [{"displayName": "models", "buckets": buckets}]


class FakeLanguageServer:
    def __init__(self, keychain: _platform.Keychain, shown: dict[str, Shown]) -> None:
        self._keychain = keychain
        self.shown = shown
        self.serving: str | None = self._login()
        # What goes wrong: a server that ignores the request to read the login again, one that
        # answers every request with this HTTP status, one that answers with something else.
        self.follows_login = True
        self.fails_with: int | None = None
        self.answers_garbage = False
        # What happens in the world while a request is being answered, e.g. the user signing in.
        self.while_asked: Callable[[str], None] | None = None
        self.requests: list[tuple[str, str]] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port: int = self._server.server_address[1]
        # Polling for the end often keeps `close` from waiting half a second in every test.
        serving = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        serving.start()

    def _login(self) -> str | None:
        raw = app_login_of(self._keychain)
        return email_of(raw) if raw else None

    def announce(self, daemon_dir: Path, pid: int | None = None) -> Path:
        """Leave the file the real server leaves, naming `pid` (this process by default)."""
        daemon_dir.mkdir(parents=True, exist_ok=True)
        path = daemon_dir / f"hub_{self.port}.json"
        hub = {
            "pid": os.getpid() if pid is None else pid,
            "httpsPort": 0,
            "httpPort": self.port,
            "lsVersion": "test",
            "csrfToken": CSRF_TOKEN,
        }
        path.write_text(json.dumps(hub), encoding="utf-8")
        return path

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def answer(self, method: str) -> dict[str, object]:
        if self.while_asked is not None:
            self.while_asked(method)
        report = self.shown.get(self.serving or "")
        match method:
            case "HasAuthToken":
                if self.follows_login:
                    self.serving = self._login()
                return {"hasToken": True}
            case "GetUserStatus" if report is not None:
                return {
                    "userStatus": {
                        "email": self.serving,
                        "cascadeModelConfigData": {"clientModelConfigs": report.model_configs()},
                    }
                }
            case "RetrieveUserQuotaSummary" if report is not None:
                return {"response": {"groups": report.summary()}}
            case _:
                return {}

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                method = self.path.removeprefix(SERVICE)
                token = self.headers.get("x-codeium-csrf-token", "")
                server.requests.append((method, token))
                self.rfile.read(int(self.headers.get("content-length", "0")))
                if token != CSRF_TOKEN:
                    self._reply(403, b"{}")
                elif server.fails_with is not None:
                    self._reply(server.fails_with, b"{}")
                elif server.answers_garbage:
                    self._reply(200, b"<html>not json</html>")
                else:
                    self._reply(200, json.dumps(server.answer(method)).encode())

            def _reply(self, status: int, body: bytes) -> None:
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                """Quiet: a test's output is for its failures."""

        return Handler
