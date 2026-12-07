"""The Antigravity app's own language server: which account it serves and what is left of its quota.

The app keeps the login it started with in memory. Its language server reads the credential store
again only when it is asked whether it has a login (`HasAuthToken`), so once `AppLogin` has handed
over another account that one request makes the running app serve the new one: no restart, and
nothing for the user to do. Each server announces itself in a `hub_<port>.json` file; the files of
servers that have gone away stay behind, so a file counts only while its process is a live part of
the app. Everything here talks to 127.0.0.1 and never goes through a proxy.

[INPUT]
- agylib._platform::AntigravityApp (POS: 平台分发入口)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.proctree::live_pids (POS: 进程树工具)
- agylib.state_file::read_object (POS: 共享状态文件)
[OUTPUT]
- AppEngine: 找出正在运行的 app 的语言服务
- AppLink: 与语言服务对话：让它重读登录、读它服务的账号与额度
- AppStatus / QuotaBucket: 语言服务报告的当前账号与各额度窗口
- AppEngineError: 语言服务没有按预期回答
[POS] app 语言服务。让正在运行的 Antigravity 不必重启就改用另一个账号，并读出它此刻的额度。
"""

from __future__ import annotations

import http.client
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from agylib._platform import AntigravityApp
from agylib.errors import UserFacingError
from agylib.proctree import live_pids
from agylib.state_file import read_object

_HOST = "127.0.0.1"
_SERVICE = "/exa.language_server_pb.LanguageServerService/"
# A request asked right after the login changed is answered only once the server has taken the
# new login in, which was seen to last several seconds on a busy machine.
_REQUEST_TIMEOUT_SECONDS = 15.0
_MAX_PORT = 65535

_NO_ANSWER = "Antigravity 没有按预期回应"


class AppEngineError(UserFacingError):
    """The language server could not be reached or did not answer as expected."""


@dataclass(frozen=True)
class QuotaBucket:
    """One quota window of one model family, e.g. Gemini's five-hour window."""

    bucket_id: str
    window: str
    # The share still available, 0.0 to 1.0; None when the server gave no figure.
    remaining: float | None


@dataclass(frozen=True)
class AppStatus:
    email: str
    # The smallest share left over the models the server reported a figure for; None when it
    # reported none.
    lowest: float | None


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _items(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _remaining(model: object) -> float | None:
    info = _mapping(_mapping(model).get("quotaInfo"))
    remaining = _number(info.get("remainingFraction"))
    if remaining is not None:
        return remaining
    # The server leaves a zero out of its message and keeps only when the quota comes back.
    return 0.0 if info.get("resetTime") else None


@dataclass(frozen=True)
class AppLink:
    """One running language server, reached over its local port."""

    port: int
    # Whoever knows it can ask the server for anything, so it never shows up in a printout.
    csrf_token: str = field(repr=False)

    def _call(self, method: str) -> Mapping[str, object]:
        headers = {
            "content-type": "application/json",
            "connect-protocol-version": "1",
            "x-codeium-csrf-token": self.csrf_token,
        }
        connection = http.client.HTTPConnection(_HOST, self.port, timeout=_REQUEST_TIMEOUT_SECONDS)
        try:
            connection.request("POST", _SERVICE + method, body=b"{}", headers=headers)
            response = connection.getresponse()
            payload = response.read()
            if response.status != http.client.OK:
                raise AppEngineError(_NO_ANSWER, f"{method}: HTTP {response.status}")
            body: object = json.loads(payload)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise AppEngineError(_NO_ANSWER, f"{method}: {exc}") from exc
        finally:
            connection.close()
        if not isinstance(body, dict):
            raise AppEngineError(_NO_ANSWER, f"{method}: the answer is not an object")
        return body

    def reread_login(self) -> None:
        """Make the server read the app's login again; it answers once it has taken it in."""
        self._call("HasAuthToken")

    def status(self) -> AppStatus:
        """The account the server serves now, with the least quota left over its models."""
        user = _mapping(self._call("GetUserStatus").get("userStatus"))
        email = user.get("email")
        if not isinstance(email, str) or not email:
            raise AppEngineError(_NO_ANSWER, "GetUserStatus: no account in the answer")
        configs = _mapping(user.get("cascadeModelConfigData")).get("clientModelConfigs")
        figures = [
            remaining for model in _items(configs) if (remaining := _remaining(model)) is not None
        ]
        return AppStatus(email, min(figures, default=None))

    def quota(self) -> tuple[QuotaBucket, ...]:
        """The quota windows of the account the server serves, as the app itself shows them."""
        summary = _mapping(self._call("RetrieveUserQuotaSummary").get("response"))
        return tuple(
            QuotaBucket(
                str(bucket.get("bucketId", "")),
                str(bucket.get("window", "")),
                _number(bucket.get("remainingFraction")),
            )
            for group in _items(summary.get("groups"))
            for bucket in map(_mapping, _items(_mapping(group).get("buckets")))
        )


@dataclass(frozen=True)
class _Hub:
    pid: int
    port: int
    csrf_token: str


def _modified(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _hub_in(path: Path) -> _Hub | None:
    data = read_object(path)
    if data is None:
        return None
    pid, port, token = data.get("pid"), data.get("httpPort"), data.get("csrfToken")
    if not (isinstance(pid, int) and isinstance(port, int) and isinstance(token, str)):
        return None
    if pid <= 0 or not 0 < port <= _MAX_PORT or not token:
        return None
    return _Hub(pid, port, token)


class AppEngine:
    """Finds the language server of the app that is running now."""

    def __init__(self, app: AntigravityApp, daemon_dir: Path) -> None:
        self._app = app
        self._daemon_dir = daemon_dir

    def connect(self) -> AppLink | None:
        """The running app's language server; None when the app is not up or cannot be told."""
        # The newest announcement first: a restarted server leaves its predecessor's file behind.
        files = sorted(self._daemon_dir.glob("hub_*.json"), key=_modified, reverse=True)
        hubs = [hub for path in files if (hub := _hub_in(path)) is not None]
        # Nothing is asked of the system while every announcement is stale.
        alive = live_pids(hub.pid for hub in hubs)
        if not alive:
            return None
        try:
            members = self._app.process_ids()
        except OSError:
            return None
        # A pid alone could have been handed to an unrelated process since the file was written.
        for hub in hubs:
            if hub.pid in alive and hub.pid in members:
                return AppLink(hub.port, hub.csrf_token)
        return None
