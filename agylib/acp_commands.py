"""Stdin command routing, permission/elicitation replies, config changes, and manual switch.

[INPUT]
- agylib.acp_client::AcpClient, AcpRpcError, JsonDict (POS: ACP stdio 客户端)
- agylib.acp_session_helpers::ConfigState, config_state_from_payload, list_workspace_files
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.errors::UserFacingError (POS: 用户可读异常)
- agylib.selection::need_of (POS: 换号与模型兼容选择)
[OUTPUT]
- QueuedPrompt / QueuedSwitch / QueuedConfig / WorkItem / CommandHost / WorkspaceFileSearch
- dispatch_stdin_line / reply_permission / reply_elicitation
- execute_set_config / execute_manual_switch
[POS] ACP 指令路由与控制处理。解析来自桌面端的 stdin NDJSON 控制指令，
      处理权限/表单应答、配置更新与手动切号。
"""

from __future__ import annotations

import contextlib
import json
import queue
import signal
import sys
import threading
import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import IO, Literal, Protocol, TextIO

from agylib import _platform
from agylib.accounts import AccountStore
from agylib.acp_client import AcpClient, AcpRpcError, JsonDict
from agylib.acp_session_helpers import ConfigState, build_prompt_blocks, list_workspace_files
from agylib.catalog import ModelCatalog
from agylib.errors import UserFacingError
from agylib.journal import Journal
from agylib.selection import Choice, Family, need_of


@dataclass(frozen=True)
class QueuedPrompt:
    turn_id: str
    text: str
    attachments: object


@dataclass(frozen=True)
class QueuedSwitch:
    account: str


@dataclass(frozen=True)
class QueuedConfig:
    config_id: str
    value: str


WorkItem = QueuedPrompt | QueuedSwitch | QueuedConfig | None


class CommandHost(Protocol):
    @property
    def cwd(self) -> Path: ...
    @property
    def store(self) -> AccountStore: ...
    @property
    def journal(self) -> Journal: ...
    def request_shutdown(self) -> None: ...
    def has_active_turn(self) -> bool: ...
    def cancel_active_turn(self) -> None: ...
    def set_pinned_mode(self, pinned: bool) -> None: ...
    def current_client(self) -> tuple[AcpClient | None, str, str, str]: ...
    def current_config(self) -> ConfigState: ...
    def update_config_from_server(self, config_id: str, value: str, options: object) -> None: ...
    def pool(self) -> Sequence[str]: ...
    def all_accounts(self) -> Sequence[str]: ...
    def catalog(self) -> ModelCatalog: ...
    def pick(
        self, store: AccountStore, pool: Sequence[str], current: str, family: Family | None
    ) -> Choice | None: ...
    def current_state(
        self,
    ) -> Literal["starting", "running", "switching", "exhausted", "failed"]: ...
    def emit_json(self, payload: JsonDict) -> None: ...
    def emit_status(
        self,
        state: Literal["starting", "running", "switching", "exhausted", "failed"] | None = None,
        message: str | None = None,
    ) -> None: ...
    def emit_notice(self, level: Literal["info", "warning", "error"], message: str) -> None: ...
    def request_workspace_files(self, request_id: str, query: str, limit: int) -> None: ...
    def resume_on(self, email: str, session_id: str) -> None: ...


class WorkspaceFileSearch:
    """Coalescing background worker for `@` workspace file lookups so stdin stays non-blocking."""

    def __init__(
        self,
        cwd: Path,
        emit_json: Callable[[JsonDict], None],
        stop_event: threading.Event,
    ) -> None:
        self._cwd = cwd
        self._emit_json = emit_json
        self._stop = stop_event
        self._cond = threading.Condition()
        self._pending: tuple[str, str, int, int] | None = None
        self._generation = 0
        self._closed = False
        self._thread: threading.Thread | None = None

    def enqueue(self, request_id: str, query: str, limit: int) -> None:
        with self._cond:
            if self._closed or self._stop.is_set():
                return
            self._generation += 1
            self._pending = (request_id, query, limit, self._generation)
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="acp-file-search", daemon=True
                )
                self._thread.start()
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._generation += 1
            self._pending = None
            self._cond.notify_all()

    def join(self, timeout: float = 1.0) -> None:
        with self._cond:
            thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def _run(self) -> None:
        while True:
            with self._cond:
                while self._pending is None and not self._closed and not self._stop.is_set():
                    self._cond.wait(timeout=0.5)
                if self._closed or self._stop.is_set():
                    return
                item = self._pending
                self._pending = None
            if item is None:
                continue
            req_id, query, limit, gen = item
            def _aborted(expected: int = gen) -> bool:
                return self._closed or self._stop.is_set() or self._generation != expected

            files = list_workspace_files(
                self._cwd,
                query,
                limit=limit,
                should_abort=_aborted,
            )
            with self._cond:
                if self._closed or self._stop.is_set() or self._generation != gen:
                    continue
            self._emit_json(
                {
                    "event": "workspace_files",
                    "request_id": req_id,
                    "query": query,
                    "files": files,
                }
            )


def reply_permission(client: AcpClient | None, payload: dict[object, object]) -> None:
    req_id = payload.get("request_id")
    if client is None or not isinstance(req_id, int | str):
        return
    outcome = str(payload.get("outcome") or "cancelled")
    option_id = str(payload.get("option_id") or "")
    body: JsonDict = (
        {"outcome": {"outcome": "selected", "optionId": option_id}}
        if outcome == "selected" and option_id
        else {"outcome": {"outcome": "cancelled"}}
    )
    with contextlib.suppress(AcpRpcError):
        client.reply(req_id, body)


def reply_elicitation(client: AcpClient | None, payload: dict[object, object]) -> None:
    req_id = payload.get("request_id")
    if client is None or not isinstance(req_id, int | str):
        return
    action = str(payload.get("action") or "cancel")
    if action not in ("accept", "decline", "cancel"):
        action = "cancel"
    result: JsonDict = {"action": action}
    content = payload.get("content")
    if action == "accept" and isinstance(content, dict):
        result["content"] = {str(k): v for k, v in content.items()}
    with contextlib.suppress(AcpRpcError):
        client.reply(req_id, result)


def dispatch_stdin_line(host: CommandHost, work_queue: queue.Queue[WorkItem], line: str) -> None:
    try:
        payload: object = json.loads(line)
    except ValueError:
        host.emit_notice("warning", "收到格式错误的指令")
        return
    if not isinstance(payload, dict):
        return
    cmd = str(payload.get("cmd") or "")
    if cmd == "shutdown":
        host.request_shutdown()
    elif cmd == "cancel":
        host.cancel_active_turn()
    elif cmd == "prompt":
        turn_id = str(payload.get("turn_id") or uuid.uuid4().hex[:12])
        work_queue.put(
            QueuedPrompt(
                turn_id=turn_id,
                text=str(payload.get("text") or ""),
                attachments=payload.get("attachments"),
            )
        )
    elif cmd == "set_config":
        cid = str(payload.get("config_id") or "")
        value = str(payload.get("value") or "")
        if cid and value:
            work_queue.put(QueuedConfig(config_id=cid, value=value))
    elif cmd == "permission_reply":
        client, _, _, _ = host.current_client()
        reply_permission(client, payload)
    elif cmd == "elicitation_reply":
        client, _, _, _ = host.current_client()
        reply_elicitation(client, payload)
    elif cmd == "switch_account":
        target = str(payload.get("account") or "").strip()
        if target:
            if host.has_active_turn() and target != host.current_client()[2]:
                host.cancel_active_turn()
            work_queue.put(QueuedSwitch(account=target))
    elif cmd == "set_mode":
        mode = str(payload.get("mode") or "")
        if mode in ("auto", "pinned"):
            host.set_pinned_mode(mode == "pinned")
    elif cmd == "list_files":
        req_id = str(payload.get("request_id") or "")
        query = str(payload.get("query") or "")
        raw_limit = payload.get("limit", 40)
        limit = raw_limit if isinstance(raw_limit, int) and raw_limit > 0 else 40
        host.request_workspace_files(req_id, query, min(limit, 100))


def execute_set_config(host: CommandHost, item: QueuedConfig) -> None:
    client, session_id, _, _ = host.current_client()
    if client is None or not session_id:
        return
    try:
        res = client.request(
            "session/set_config_option",
            {"sessionId": session_id, "configId": item.config_id, "value": item.value},
            timeout=15.0,
        )
        host.update_config_from_server(item.config_id, item.value, res.get("configOptions"))
        host.emit_status()
    except AcpRpcError as exc:
        host.emit_notice("warning", f"更新设置失败：{exc}")


def execute_manual_switch(host: CommandHost, target: str) -> None:
    _, session_id, account, model = host.current_client()
    if not session_id:
        host.emit_notice("error", "当前会话尚未就绪，暂无法切换账号")
        return
    resolved = target
    if target == "auto":
        pool = list(host.pool())
        catalog = host.catalog()
        need = need_of(model, catalog, [account, *pool])
        capable = need.capable(pool, catalog, exclude=account)
        choice = host.pick(host.store, capable, account, need.family)
        if choice is None:
            host.emit_notice("warning", need.shortage(capable))
            return
        resolved = choice.email
    elif resolved not in host.all_accounts():
        host.emit_notice("error", f"账号 {resolved} 不在账号列表中")
        return

    if resolved == account:
        host.emit_status("running", "")
        return
    previous_state = host.current_state()
    host.emit_status("switching", f"正在切换到 {resolved}…")
    try:
        host.resume_on(resolved, session_id)
        host.journal.record(f"手动切换至 {resolved} 继续会话")
        host.emit_status("running", "")
    except UserFacingError as exc:
        host.journal.record(exc.for_journal())
        host.emit_notice("error", str(exc))
        next_state = previous_state if host.current_client()[0] is not None else "failed"
        host.emit_status(next_state, str(exc))


def run_worker_loop(
    stop_event: threading.Event,
    work_queue: queue.Queue[WorkItem],
    host: CommandHost,
    run_prompt: Callable[[str, list[JsonDict]], None],
) -> None:
    """Drain queued prompt/config/switch work items sequentially until stopped."""
    while not stop_event.is_set():
        item = work_queue.get()
        if item is None:
            break
        if isinstance(item, QueuedPrompt):
            blocks = build_prompt_blocks(item.text, item.attachments, host.cwd)
            if blocks:
                run_prompt(item.turn_id, blocks)
        elif isinstance(item, QueuedConfig):
            execute_set_config(host, item)
        else:
            execute_manual_switch(host, item.account)


_SignalHandler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None


@contextlib.contextmanager
def supervisor_signal_guard(on_signal: Callable[[], None]) -> Iterator[None]:
    """Trigger `on_signal` on termination signals in the main thread and restore handlers."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def handler(_signum: int, _frame: FrameType | None) -> None:
        on_signal()

    saved: list[tuple[signal.Signals, _SignalHandler]] = []
    for sig in _platform.supervisor_signals():
        with contextlib.suppress(ValueError, OSError):
            saved.append((sig, signal.signal(sig, handler)))
    try:
        yield
    finally:
        for sig, previous in saved:
            with contextlib.suppress(ValueError, OSError):
                signal.signal(sig, previous if previous is not None else signal.SIG_DFL)


def read_stdin_loop(
    stop_event: threading.Event,
    stdin_stream: TextIO | None,
    on_line: Callable[[str], None],
) -> None:
    """Read UTF-8 NDJSON command lines cleanly across POSIX and Windows until EOF or stop."""
    stream: IO[str] | TextIO | None = stdin_stream
    use_binary = False
    if stream is None:
        if hasattr(sys.stdin, "buffer") and sys.stdin.buffer is not None:
            use_binary = True
        else:
            stream = sys.stdin

    while not stop_event.is_set():
        if use_binary:
            raw = sys.stdin.buffer.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").strip()
        else:
            assert stream is not None
            line = stream.readline()
            if not line:
                break
            line = line.strip()
        if line:
            on_line(line)

