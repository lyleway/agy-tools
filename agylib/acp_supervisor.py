"""Desktop ACP session supervisor: slot lock, lifecycle orchestration, and turn coordination.

[INPUT]
- agylib.accounts::AccountError, AccountStore (POS: 钥匙串槽位与跨进程互斥)
- agylib.acp_client::AcpClient, AcpRpcError, JsonDict, RequestId (POS: ACP stdio RPC 客户端)
- agylib.acp_commands (POS: stdin NDJSON 控制指令路由、信号守卫与手动切号)
- agylib.acp_runtime (POS: 启动握手、日志初始化、事件整理与反向请求)
- agylib.acp_session_helpers (POS: ACP 配置与多模态块)
- agylib.acp_turn (POS: 回合执行、429 抑制与自动换号)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.conversation_meta::ConversationLogTail (POS: 连接异常日志监听)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.events::ConnectionProblem, EventTail, StopEvent (POS: Stop 钩子事件)
- agylib.journal::Journal (POS: 切换日志与通知)
- agylib.launch::put_back (POS: 槽位归还)
- agylib.supervisor_settings::Settings (POS: 超时与重试参数)
[OUTPUT]
- AcpSupervisor: 面向桌面端的 ACP 单引擎监管状态机与生命周期协调器
[POS] ACP 会话监管器。协调账号槽位锁、非阻塞认证放行、权限/表单转发、手动换号与会话清理。
"""

from __future__ import annotations

import contextlib
import json
import queue
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal, TextIO

from agylib.accounts import AccountError, AccountStore
from agylib.acp_client import AcpClient, AcpRpcError, JsonDict, RequestId
from agylib.acp_commands import (
    QueuedConfig,
    QueuedPrompt,
    QueuedSwitch,
    WorkItem,
    WorkspaceFileSearch,
    dispatch_stdin_line,
    execute_manual_switch,
    execute_set_config,
    read_stdin_loop,
    supervisor_signal_guard,
)
from agylib.acp_runtime import (
    elicitation_request_event,
    permission_request_event,
    prepare_session_files,
    process_session_update,
    ready_event_payload,
    spawn_and_handshake,
    status_event_payload,
)
from agylib.acp_session_helpers import (
    ConfigState,
    build_prompt_blocks,
    config_state_from_payload,
)
from agylib.acp_turn import (
    Picker,
    SessionState,
    TurnTracker,
    drain_turn_signals,
    execute_prompt_loop,
)
from agylib.catalog import ModelCatalog
from agylib.conversation_meta import ConversationLogTail
from agylib.errors import UserFacingError
from agylib.events import ConnectionProblem, EventTail, StopEvent
from agylib.journal import Journal
from agylib.launch import put_back
from agylib.selection import Choice, Family
from agylib.supervisor_settings import Settings

EmitFn = Callable[[JsonDict], None]
_EXIT_NOT_STARTED = 2


def _default_emit(payload: JsonDict) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


class AcpSupervisor:
    """Drives one supervised `agy acp` session over NDJSON commands/events."""

    def __init__(
        self,
        *,
        agy_bin: Path,
        store: AccountStore,
        pool: Callable[[], Sequence[str]],
        all_accounts: Callable[[], Sequence[str]],
        pick: Picker,
        catalog: Callable[[], ModelCatalog],
        journal: Journal,
        events_dir: Path,
        log_file: Path,
        cwd: Path,
        initial_account: str,
        pinned: bool,
        initial_model: str = "",
        initial_mode: str = "",
        initial_thought_level: str = "",
        resume_id: str = "",
        load_id: str = "",
        emit: EmitFn | None = None,
        stdin_stream: TextIO | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._agy_bin = agy_bin
        self.store = store
        self._pool = pool
        self._all_accounts = all_accounts
        self._pick = pick
        self._catalog = catalog
        self.journal = journal
        self._events_dir = events_dir
        self._log_file = log_file
        self.cwd = cwd
        self._account = initial_account
        self._pinned = pinned
        self._desired_model = initial_model
        self._desired_mode = initial_mode
        self._desired_thought = initial_thought_level
        self._resume_id = resume_id
        self._load_id = load_id
        self._emit = emit or _default_emit
        self._stdin = stdin_stream
        self._settings = settings or Settings()

        self._emit_lock = threading.Lock()
        self._slot_mutex = threading.Lock()
        self._client_lock = threading.Lock()
        self.stop_event = threading.Event()
        self._boot_ready = threading.Event()
        self._queue: queue.Queue[WorkItem] = queue.Queue()

        self._client: AcpClient | None = None
        self._session_id = load_id or resume_id
        self._state: SessionState = "starting"
        self._status_message = ""
        self._connection_problem: ConnectionProblem | None = None
        self._config = ConfigState(
            model=initial_model,
            thought_level=initial_thought_level,
            permission_mode=initial_mode,
        )
        self._events_file: Path | None = None
        self._events_tail: EventTail | None = None
        self._log_tail: ConversationLogTail | None = None
        self.tracker = TurnTracker()
        self._boot_error: str | None = None
        self._boot_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._file_search = WorkspaceFileSearch(cwd, self.emit_json, self.stop_event)

    def is_pinned(self) -> bool:
        return self._pinned

    def set_pinned_mode(self, pinned: bool) -> None:
        self._pinned = pinned
        self.emit_status()

    def current_state(self) -> SessionState:
        return self._state

    def current_config(self) -> ConfigState:
        return self._config

    def continue_prompt_text(self) -> str:
        return self._settings.continue_prompt

    def pool(self) -> Sequence[str]:
        return self._pool()

    def all_accounts(self) -> Sequence[str]:
        return self._all_accounts()

    def catalog(self) -> ModelCatalog:
        return self._catalog()

    def pick(
        self, store: AccountStore, pool: Sequence[str], current: str, family: Family | None
    ) -> Choice | None:
        return self._pick(store, pool, current, family)

    def current_client(self) -> tuple[AcpClient | None, str, str, str]:
        with self._client_lock:
            return self._client, self._session_id, self._account, self._config.model

    def update_config_from_server(self, config_id: str, value: str, options: object) -> None:
        if config_id == "model":
            self._desired_model = value
        elif config_id == "thought_level":
            self._desired_thought = value
        elif config_id == "mode":
            self._desired_mode = value
        self._config = config_state_from_payload(options, previous=self._config)

    def signal_tails(self) -> tuple[EventTail | None, ConversationLogTail | None]:
        return self._events_tail, self._log_tail

    def drain_signals(
        self, session_id: str, events_tail: EventTail | None, log_tail: ConversationLogTail | None
    ) -> tuple[StopEvent | None, ConnectionProblem | None]:
        quota_event, problem, changed = drain_turn_signals(session_id, events_tail, log_tail)
        if changed:
            self.update_connection_problem(problem)
        return quota_event, problem

    def update_connection_problem(self, problem: ConnectionProblem | None) -> None:
        if problem != self._connection_problem:
            self._connection_problem = problem
            self.emit_status()

    def resume_on(self, email: str, session_id: str) -> None:
        self._open_session_on(email, resume_id=session_id)

    def emit_json(self, payload: JsonDict) -> None:
        with self._emit_lock:
            self._emit(payload)

    def emit_status(self, state: SessionState | None = None, message: str | None = None) -> None:
        if state is not None:
            self._state = state
        if message is not None:
            self._status_message = message
        self.emit_json(
            status_event_payload(
                state=self._state,
                pinned=self._pinned,
                account=self._account,
                config=self._config,
                session_id=self._session_id,
                message=self._status_message,
                connection_problem=self._connection_problem,
            )
        )

    def emit_notice(self, level: Literal["info", "warning", "error"], message: str) -> None:
        self.emit_json({"event": "notice", "level": level, "message": message})

    def request_workspace_files(self, request_id: str, query: str, limit: int) -> None:
        self._file_search.enqueue(request_id, query, limit)

    def run(self) -> int:
        """Start `agy acp`, process stdin commands until shutdown/EOF, and clean up."""
        with supervisor_signal_guard(self.request_shutdown):
            try:
                self.emit_status("starting")
                self._boot_thread = threading.Thread(
                    target=self._boot_with_lock, name="acp-boot", daemon=True
                )
                self._worker_thread = threading.Thread(
                    target=self._worker_loop, name="acp-worker", daemon=True
                )
                self._boot_thread.start()
                self._worker_thread.start()
                self._boot_ready.wait()
                if self._boot_error is not None:
                    self.stop_event.set()
                    self._queue.put(None)
                    return _EXIT_NOT_STARTED
                read_stdin_loop(
                    self.stop_event,
                    self._stdin,
                    lambda line: dispatch_stdin_line(self, self._queue, line),
                )
                return 0
            finally:
                self.stop_event.set()
                self._file_search.close()
                self._queue.put(None)
                self._stop_active_client()
                for t in (self._worker_thread, self._boot_thread):
                    if t is not None:
                        t.join(timeout=3.0)
                self._file_search.join(timeout=1.0)
                if self._events_file is not None:
                    self._events_file.unlink(missing_ok=True)

    def request_shutdown(self) -> None:
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        self._file_search.close()
        self.cancel_active_turn()
        self._queue.put(None)

    def cancel_active_turn(self) -> None:
        self.tracker.cancelled = True
        with self._client_lock:
            client = self._client
        if client is not None and self._session_id:
            with contextlib.suppress(AcpRpcError):
                client.notify("session/cancel", {"sessionId": self._session_id})

    def _boot_with_lock(self) -> None:
        try:
            self._open_session_on(
                self._account,
                resume_id=self._resume_id,
                load_id=self._load_id,
                initial_boot=True,
            )
        except UserFacingError as exc:
            self.journal.record(exc.for_journal())
            self._boot_error = str(exc)
            self.emit_status("failed", str(exc))
            self._boot_ready.set()
        except Exception as exc:
            msg = f"启动会话失败：{exc}"
            self.journal.record(msg)
            self._boot_error = msg
            self.emit_status("failed", msg)
            self._boot_ready.set()

    def _open_session_on(
        self, email: str, *, resume_id: str = "", load_id: str = "", initial_boot: bool = False
    ) -> None:
        with self._slot_mutex, self.store.locked(
            timeout=self._settings.lock_timeout_seconds,
            on_wait=lambda: self.emit_notice("info", "另一个操作正在使用账号，正在排队等待…"),
        ):
            if self.stop_event.is_set():
                return
            original = self.store.slot_raw()
            try:
                self.store.activate(email)
                self._account = email
                self._stop_active_client()
                ev_file, ev_tail, log_tail = prepare_session_files(
                    self._log_file, self._events_dir, self._events_file
                )
                self._events_file, self._events_tail, self._log_tail = ev_file, ev_tail, log_tail
                hs = spawn_and_handshake(
                    agy_bin=self._agy_bin, cwd=self.cwd, log_file=self._log_file,
                    events_file=ev_file, expected_email=email, resume_id=resume_id,
                    load_id=load_id, base_config=self._config, desired_model=self._desired_model,
                    desired_thought=self._desired_thought, desired_mode=self._desired_mode,
                    settings=self._settings, stop_event=self.stop_event, emit=self.emit_json,
                    on_notification=self._on_acp_notification, on_request=self._on_acp_request,
                    on_exit=self._on_acp_exit,
                )
                self._session_id, self._config = hs.session_id, hs.config
                with self._client_lock:
                    self._client = hs.client
                self._state, self._status_message, self._connection_problem = "running", "", None
                self.emit_json(
                    ready_event_payload(
                        session_id=hs.session_id, account=email, pinned=self._pinned,
                        config=self._config, resumed=bool(resume_id), loaded=bool(load_id),
                        agent_info=hs.agent_info,
                    )
                )
                self.emit_status("running", "")
                if initial_boot:
                    self._boot_ready.set()
                elapsed = time.monotonic() - hs.auth_completed_at
                rem = max(0.0, self._settings.credential_grace_seconds - elapsed)
                self.stop_event.wait(timeout=rem)
            except Exception:
                self._stop_active_client()
                raise
            finally:
                with contextlib.suppress(AccountError):
                    put_back(self.store, original, settle=0.0)

    def _on_acp_notification(self, method: str, params: JsonDict) -> None:
        if method != "session/update":
            return
        updated = process_session_update(
            params,
            self._config,
            self._desired_mode,
            self.tracker,
            emit_json=self.emit_json,
            emit_status=self.emit_status,
        )
        if updated is not None:
            self._config, self._desired_mode = updated

    def _on_acp_request(self, req_id: RequestId, method: str, params: JsonDict) -> None:
        if method == "session/request_permission":
            self.emit_json(permission_request_event(req_id, self._session_id, params))
            return
        if method == "elicitation/create":
            self.emit_json(elicitation_request_event(req_id, self._session_id, params))
            return
        with self._client_lock:
            client = self._client
        if client is not None:
            with contextlib.suppress(AcpRpcError):
                client.reply_error(req_id, -32601, f"Unsupported method: {method}")

    def _on_acp_exit(self, code: int | None) -> None:
        if self.stop_event.is_set() or self._state == "switching":
            return
        with self._client_lock:
            if self._client is None or self._client.returncode() is None:
                return
        if code not in (0, None):
            self.emit_status("failed", f"底层进程意外退出（退出码 {code}）")

    def _stop_active_client(self) -> None:
        with self._client_lock:
            client = self._client
            self._client = None
        if client is not None:
            client.stop(
                grace_seconds=self._settings.terminate_timeout_seconds,
                reap_seconds=self._settings.helper_grace_seconds,
            )

    def _worker_loop(self) -> None:
        while not self.stop_event.is_set():
            item = self._queue.get()
            if item is None:
                break
            if isinstance(item, QueuedPrompt):
                blocks = build_prompt_blocks(item.text, item.attachments, self.cwd)
                if blocks:
                    execute_prompt_loop(self, item.turn_id, blocks)
            elif isinstance(item, QueuedConfig):
                execute_set_config(self, item)
            elif isinstance(item, QueuedSwitch):
                execute_manual_switch(self, item.account)
