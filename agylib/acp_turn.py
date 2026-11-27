"""ACP prompt execution loop, Stop-hook signal draining, 429 suppression, and auto-handoff.

[INPUT]
- agylib.accounts::AccountStore (POS: 钥匙串槽位)
- agylib.acp_client::AcpClient, AcpRpcError, JsonDict (POS: ACP stdio 客户端)
- agylib.app_login::AppLoginSync (POS: app 登录同步)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.conversation_meta::ConversationLogTail (POS: 连接异常日志)
- agylib.errors::UserFacingError (POS: 用户可读异常)
- agylib.events::classify, connection_problem_of, ConnectionProblem, EventTail, StopEvent, Verdict
- agylib.journal::Journal (POS: 切换日志与通知)
- agylib.selection::Choice, Family, need_of (POS: 换号与模型兼容选择)
- agylib.supervisor_messages::pinned_exhausted, switched (POS: 切换提示文案)
[OUTPUT]
- TurnTracker / TurnHost / drain_turn_signals / execute_prompt_loop
[POS] ACP 回合执行与配额接力。执行单轮对话、检测并抑制 429 错误片段、
      在自动模式下选择可用账号并用 session/resume 无缝续接。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from agylib.accounts import AccountStore
from agylib.acp_client import AcpClient, AcpRpcError, JsonDict
from agylib.app_login import AppLoginSync
from agylib.catalog import ModelCatalog
from agylib.conversation_meta import ConversationLogTail
from agylib.errors import UserFacingError
from agylib.events import (
    ConnectionProblem,
    EventTail,
    StopEvent,
    Verdict,
    classify,
    connection_problem_of,
)
from agylib.journal import Journal
from agylib.selection import Choice, Family, need_of
from agylib.supervisor_messages import pinned_exhausted, switched

SessionState = Literal["starting", "running", "switching", "exhausted", "failed"]
Picker = Callable[[AccountStore, Sequence[str], str, Family | None], Choice | None]

_MAX_SWITCHES_PER_TURN = 5


@dataclass
class TurnTracker:
    """Mutable per-turn signals updated asynchronously as `session/update` arrives."""

    active: bool = False
    cancelled: bool = False
    productive: bool = False
    quota_tail_chunks: int = 0

    def reset(self) -> None:
        self.cancelled = False
        self.productive = False
        self.quota_tail_chunks = 0


class TurnHost(Protocol):
    """Minimal supervisor capabilities needed by `execute_prompt_loop`."""

    @property
    def stop_event(self) -> threading.Event: ...

    @property
    def tracker(self) -> TurnTracker: ...

    def current_client(self) -> tuple[AcpClient | None, str, str, str]:
        """Return `(client, session_id, account, model)`."""
        ...

    def is_pinned(self) -> bool: ...
    def drain_signals(
        self,
        session_id: str,
        events_tail: EventTail | None,
        log_tail: ConversationLogTail | None,
    ) -> tuple[StopEvent | None, ConnectionProblem | None]: ...
    def signal_tails(self) -> tuple[EventTail | None, ConversationLogTail | None]: ...
    def update_connection_problem(self, problem: ConnectionProblem | None) -> None: ...
    def emit_json(self, payload: JsonDict) -> None: ...
    def emit_status(
        self, state: SessionState | None = None, message: str | None = None
    ) -> None: ...
    def emit_notice(self, level: Literal["info", "warning", "error"], message: str) -> None: ...
    def pool(self) -> Sequence[str]: ...
    def catalog(self) -> ModelCatalog: ...
    def pick(
        self, store: AccountStore, pool: Sequence[str], current: str, family: Family | None
    ) -> Choice | None: ...
    @property
    def store(self) -> AccountStore: ...
    @property
    def journal(self) -> Journal: ...
    @property
    def app_login(self) -> AppLoginSync | None:
        """Follows an automatic switch in the Antigravity app; None leaves the app alone."""
        ...

    def continue_prompt_text(self) -> str: ...
    def resume_on(self, email: str, session_id: str) -> None: ...


def drain_turn_signals(
    session_id: str,
    events_tail: EventTail | None,
    log_tail: ConversationLogTail | None,
) -> tuple[StopEvent | None, ConnectionProblem | None, bool]:
    """Read new Stop events and log connection problems for `session_id`."""
    quota_event: StopEvent | None = None
    problem: ConnectionProblem | None = None
    problem_changed = False
    if events_tail is not None:
        for ev in events_tail.poll():
            if ev.conversation_id and ev.conversation_id != session_id:
                continue
            if classify(ev) == Verdict.QUOTA:
                quota_event = ev
            elif (cp := connection_problem_of(ev)) is not None:
                problem = cp
                problem_changed = True
    if log_tail is not None:
        log_tail.poll()
        changed, log_problem = log_tail.take_problem_update()
        if changed:
            problem = log_problem
            problem_changed = True
    return quota_event, problem, problem_changed


def _emit_turn_done(
    host: TurnHost,
    session_id: str,
    turn_id: str,
    stop_reason: str,
    suppress_quota_chunks: int = 0,
) -> None:
    host.emit_json(
        {
            "event": "turn_done",
            "session_id": session_id,
            "turn_id": turn_id,
            "stop_reason": stop_reason,
            "suppress_quota_chunks": suppress_quota_chunks,
        }
    )


def _finish_exhausted(
    host: TurnHost,
    session_id: str,
    turn_id: str,
    suppress_count: int,
    message: str,
) -> None:
    _emit_turn_done(host, session_id, turn_id, "exhausted", suppress_count)
    host.journal.alert(message)
    host.emit_status("exhausted", message)


def execute_prompt_loop(host: TurnHost, turn_id: str, initial_blocks: list[JsonDict]) -> None:
    """Run `session/prompt`, handling quota exhaustion with auto account rotation & resume."""
    current_turn_id = turn_id
    current_blocks = initial_blocks
    auto_continued = False
    consecutive_switches = 0

    while not host.stop_event.is_set():
        client, session_id, account, model = host.current_client()
        if client is None or not session_id:
            host.emit_notice("error", "会话连接已断开")
            return

        host.tracker.reset()
        host.emit_json(
            {
                "event": "turn_start",
                "session_id": session_id,
                "turn_id": current_turn_id,
                "auto_continued": auto_continued,
            }
        )

        host.tracker.active = True
        try:
            result = client.request(
                "session/prompt",
                {"sessionId": session_id, "prompt": current_blocks},
                timeout=None,
            )
        except AcpRpcError as exc:
            host.tracker.active = False
            reason = "cancelled" if host.tracker.cancelled else "error"
            _emit_turn_done(host, session_id, current_turn_id, reason)
            if not host.tracker.cancelled and not host.stop_event.is_set():
                host.emit_notice("error", f"请求执行失败：{exc}")
            return
        finally:
            host.tracker.active = False

        stop_reason = str(result.get("stopReason") or "end_turn")
        events_tail, log_tail = host.signal_tails()
        quota_event, problem = host.drain_signals(session_id, events_tail, log_tail)
        if problem is not None:
            host.update_connection_problem(problem)

        suppress_count = host.tracker.quota_tail_chunks
        if quota_event is None and suppress_count > 0 and not host.tracker.cancelled:
            quota_event = StopEvent(
                conversation_id=session_id,
                model_name=model,
                termination_reason="ERROR",
                error="RESOURCE_EXHAUSTED (code 429)",
                fully_idle=True,
            )

        if quota_event is None or host.tracker.cancelled:
            _emit_turn_done(host, session_id, current_turn_id, stop_reason)
            return

        if host.is_pinned():
            _finish_exhausted(
                host, session_id, current_turn_id, suppress_count, pinned_exhausted(quota_event)
            )
            return

        consecutive_switches = 1 if host.tracker.productive else consecutive_switches + 1
        if consecutive_switches > _MAX_SWITCHES_PER_TURN:
            _finish_exhausted(
                host,
                session_id,
                current_turn_id,
                suppress_count,
                "连续多个账号均触发额度上限，已暂停自动续接",
            )
            return

        pool = list(host.pool())
        catalog = host.catalog()
        effective_model = quota_event.model_name or model
        need = need_of(effective_model, catalog, [account, *pool])
        capable = need.capable(pool, catalog, exclude=account)
        choice = host.pick(host.store, capable, account, need.family)
        if choice is None:
            _finish_exhausted(
                host, session_id, current_turn_id, suppress_count, need.shortage(capable)
            )
            return

        handoff_msg = switched(account, choice, quota_event)
        _emit_turn_done(host, session_id, current_turn_id, "quota_handoff", suppress_count)
        host.emit_status("switching", handoff_msg)
        host.journal.record(handoff_msg)
        try:
            host.resume_on(choice.email, session_id)
        except UserFacingError as exc:
            host.journal.record(exc.for_journal())
            host.emit_status("failed", str(exc))
            return
        host.emit_status("running", "")
        if host.app_login is not None:
            host.journal.record(host.app_login.follow(account, choice.email, pool))
        current_turn_id = f"{turn_id}-cont-{consecutive_switches}"
        current_blocks = [{"type": "text", "text": host.continue_prompt_text()}]
        auto_continued = True
