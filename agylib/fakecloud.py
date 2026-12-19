"""Loopback stand-in for agy's Cloud Code server.

agy talks to whatever CLOUD_CODE_URL names. This server answers every request from canned data
and never contacts anything else: the model call gets the quota error an exhausted account gets,
the rest gets just enough of an account (a tier, one model, the hook and skill feature flags) for
agy to get as far as the model call. That reproduces a quota incident offline without spending any
quota and without a single credential leaving this machine through our code.

[INPUT] 无项目内依赖
[OUTPUT]
- serve / Server: 启动假服务；Server 记下收到的请求，数得出模型调用，并分出会话本身的调用
- QUOTA_MESSAGE: 额度耗尽的错误文本
[POS] Cloud Code 假服务。本机回环服务：全部用预置数据应答，只对模型调用返回额度耗尽错误，
      不向任何外部地址转发，供钩子自检与端到端测试使用；对端中途断开也不向终端输出。
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RESETS_IN = "33m32s"
QUOTA_MESSAGE = (
    "Individual quota reached. Please upgrade your subscription to increase your limits. "
    f"Resets in {RESETS_IN}."
)

_MODEL_ID = "gemini-4-hydrogen-high"
_TIER = {"id": "free-tier", "name": "Antigravity"}
# agy only runs hooks, and offers skills as slash commands, when the server switches these
# features on for the account.
_FEATURE_FLAGS = (
    "enable-customization-kind-hooks",
    "enable-hook-status",
    "json-hooks-enabled",
    "enable-customization-kind-skill",
)
# What agy calls its own model requests that are not the conversation (naming a new conversation
# after its first message).
_HOUSEKEEPING_REQUEST = "checkpoint"

# What agy needs from each Cloud Code call to reach the model call; any other call gets `{}`.
_CANNED: Mapping[str, object] = {
    "loadcodeassist": {
        "currentTier": _TIER,
        "allowedTiers": [{**_TIER, "isDefault": True}],
        "cloudaicompanionProject": "aicode-consumers",
    },
    "fetchuserinfo": {"userSettings": {}, "regionCode": "US"},
    "fetchavailablemodels": {
        "models": {
            _MODEL_ID: {
                "displayName": "Gemini 4 Hydrogen (High)",
                "supportsImages": True,
                "supportsThinking": True,
                "recommended": True,
                "maxTokens": 1048576,
                "maxOutputTokens": 262144,
                "model": "MODEL_PLACEHOLDER_M525",
                "apiProvider": "API_PROVIDER_GOOGLE_GEMINI",
                "modelProvider": "MODEL_PROVIDER_GOOGLE",
                "thinkingLevel": 3,
            }
        },
        "defaultAgentModelId": _MODEL_ID,
        "agentModelSorts": [{"displayName": "Recommended", "groups": [{"modelIds": [_MODEL_ID]}]}],
    },
    "listexperiments": {
        "experimentIds": [],
        "flags": [{"name": name, "boolValue": True} for name in _FEATURE_FLAGS],
    },
}


def _read_body(handler: BaseHTTPRequestHandler) -> bytes:
    """Read the request to its end so the reply is not answered into a half-read stream."""
    if handler.headers.get("Transfer-Encoding", "").lower() == "chunked":
        chunks: list[bytes] = []
        while True:
            size = int(handler.rfile.readline().split(b";")[0].strip() or b"0", 16)
            if size == 0:
                handler.rfile.readline()
                return b"".join(chunks)
            chunks.append(handler.rfile.read(size))
            handler.rfile.readline()
    return handler.rfile.read(int(handler.headers.get("Content-Length", "0")))


def is_model_call(path: str) -> bool:
    """Whether a request is the model call: the one an exhausted account is refused."""
    return "generatecontent" in path.lower()


def _is_for_the_conversation(body: bytes) -> bool:
    """Whether a model call carries the conversation, not one of agy's own housekeeping requests."""
    try:
        request: object = json.loads(body)
    except ValueError:
        return True
    return not (isinstance(request, dict) and request.get("requestType") == _HOUSEKEEPING_REQUEST)


def _answer(path: str) -> tuple[int, object]:
    if is_model_call(path):
        error = {"code": 429, "message": QUOTA_MESSAGE, "status": "RESOURCE_EXHAUSTED"}
        return 429, {"error": error}
    lowered = path.lower()
    return 200, next((body for rpc, body in _CANNED.items() if rpc in lowered), {})


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def do_POST(self) -> None:
        self._handle()

    def do_GET(self) -> None:
        self._handle()

    def _handle(self) -> None:
        request_body = _read_body(self)
        if is_model_call(self.path):
            self.server.model_log.append(_is_for_the_conversation(request_body))
        self.server.requests.append(self.path)
        status, answer = _answer(self.path)
        payload = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = True

    def log_message(self, format: str, *args: object) -> None:
        """Stay silent: the server runs inside test output."""


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.requests: list[str] = []
        # One entry per model call: whether it carries the conversation itself.
        self.model_log: list[bool] = []

    def handle_error(self, request: object, client_address: object) -> None:
        """Stay silent: the terminal of a live session, beside which the self-test may run, is
        not ours to write on. What fails here is agy hanging up mid-exchange (it stopped, or was
        killed), and a reply that went wrong fails the caller's own assertion."""

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    @property
    def model_calls(self) -> int:
        """How many model calls agy has made so far."""
        return sum(map(is_model_call, self.requests))

    @property
    def conversation_calls(self) -> int:
        """How many of those carry the conversation: a command answered by a hook has none.

        agy also names a new conversation after its first message with a small call of its own;
        that one is counted in `model_calls` only.
        """
        return sum(self.model_log)


@contextmanager
def serve() -> Iterator[Server]:
    """Run the fake server; `server.url` is what CLOUD_CODE_URL should be."""
    server = Server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
