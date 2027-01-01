"""Conversation metadata, turn activity, and connection error tracking for a session.

[INPUT]
- agylib.agy_process::Launch (POS: agy 子进程)
- agylib.conversation_meta::ConversationLogTail, SummaryReader, TurnActivity,
  app_data_dir_from_transcript, normalize_title (POS: 对话元数据)
- agylib.events::ConnectionProblem, StopEvent, connection_problem_of (POS: Stop 事件解析)
- agylib.hud::Status (POS: 会话 HUD)
- agylib.proctree::detached_children, live_pids (POS: 进程树工具)
- agylib.session_activity::activity_of (POS: 会话活动判定)
- agylib.session_status::ContextUsage, SessionStatus (POS: 会话状态文件)
[OUTPUT]
- TurnTracker: 维护当前会话 ID、模型 id（含跨家族切换同步）、标题、会话活动、上下文用量、后台脚本
  进程与连接异常
[POS] 会话活动追踪器。融合 agy 日志、SQLite 摘要、状态栏载荷与独立子进程组状态，驱动 SessionStatus
      同步。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from agylib import proctree
from agylib.agy_process import Launch
from agylib.conversation_meta import (
    ConversationLogTail,
    SummaryReader,
    TurnActivity,
    app_data_dir_from_transcript,
    normalize_title,
)
from agylib.events import ConnectionProblem, StopEvent, connection_problem_of
from agylib.hud import Status
from agylib.session_activity import activity_of
from agylib.session_status import ContextUsage, SessionStatus


def _context_of(live: Status | None) -> ContextUsage | None:
    """The context in the newest payload; None until it tells the length agy compacts at."""
    context = live.context if live is not None else None
    if context is None or not context.compacts_at:
        return None
    return ContextUsage(context.used, context.compacts_at, context.window)


class TurnTracker:
    """Tracks conversation identity, model, what the session does, and connection diagnostics."""

    def __init__(
        self,
        *,
        log_file: Path | None,
        app_data_dir: Path | None,
        initial_conversation_id: str = "",
        model_id_for_label: Callable[[str], str | None] | None = None,
    ) -> None:
        self.conversation_id = initial_conversation_id
        self._fallback_title = ""
        self._log_tail = ConversationLogTail(log_file) if log_file is not None else None
        self._summaries = SummaryReader(app_data_dir)
        self._connection_problem: ConnectionProblem | None = None
        self._connection_problem_at = 0.0
        self._turn_active = False
        self._turn_from_log = False
        self._waiting_background = False
        self._startup_detached_pids: set[int] = set()
        self._background_pids: set[int] = set()
        self._observed_db_activity: dict[str, TurnActivity] = {}
        self._live: Status | None = None
        # The last valid model-reported context of this agy process; a payload with no reported
        # tokens leaves it in place instead of falling back to the tokenizer estimate.
        self._context: ContextUsage | None = None
        self._model = ""
        self._model_label = ""
        self._model_id_for_label = model_id_for_label

    @property
    def model_id(self) -> str:
        """The model the session last ran on, empty until one is known."""
        return self._model

    @property
    def live_observed(self) -> bool:
        """Whether agy has reported a status payload this launch."""
        return self._live is not None

    def set_conversation(self, conversation_id: str) -> None:
        if conversation_id and conversation_id != self.conversation_id:
            self.conversation_id = conversation_id
            self._fallback_title = ""

    def set_model(self, model_id: str) -> None:
        """Record the model a cross-family move launched the session on."""
        if model_id:
            self._model = model_id

    def reset_for_switch(self, conversation_id: str) -> None:
        """Reset per-launch turn and log state when switching to a new agy process."""
        if conversation_id:
            self.conversation_id = conversation_id
        self._log_tail = None
        self._connection_problem = None
        self._connection_problem_at = 0.0
        self._turn_active = True
        self._turn_from_log = False
        self._waiting_background = False
        self._startup_detached_pids.clear()
        self._background_pids.clear()
        self._observed_db_activity.clear()
        self._live = None
        self._context = None

    def snapshot_startup_detached(self, launch: Launch) -> None:
        if launch.child.poll() is None:
            self._startup_detached_pids = proctree.detached_children(launch.child.pid)

    def observe_live(self, live: Status | None) -> None:
        """Take the newest status payload of this launch's agy, None while it has given none."""
        self._live = live
        reading = _context_of(live)
        if reading is not None:
            self._context = reading

    def observe_model_label(self, label: str) -> None:
        """Take a model display label from agy's log or status line, keeping the last known id."""
        cleaned = label.strip()
        if not cleaned or cleaned == self._model_label:
            return
        self._model_label = cleaned
        if self._model_id_for_label is not None and (model_id := self._model_id_for_label(cleaned)):
            self._model = model_id

    def poll_log(self) -> None:
        if self._log_tail is None:
            return
        logged = self._log_tail.poll()
        if self._log_tail.app_data_dir is not None:
            self._summaries.set_app_data_dir(self._log_tail.app_data_dir)
        if logged is not None:
            self.set_conversation(logged)
        if label := self._log_tail.take_selected_model():
            self.observe_model_label(label)
        if self._log_tail.take_turn_started():
            self._turn_active = True
            self._turn_from_log = True
            self._waiting_background = False
            self._background_pids.clear()
        changed, log_problem = self._log_tail.take_problem_update()
        if changed:
            self._connection_problem = log_problem
            self._connection_problem_at = time.time() if log_problem is not None else 0.0

    def observe_stop(self, event: StopEvent, launch: Launch) -> None:
        self.set_conversation(event.conversation_id)
        if event.model_name:
            self._model = event.model_name
        if event.last_user_input and not self._fallback_title:
            self._fallback_title = normalize_title(event.last_user_input)
        data_dir = app_data_dir_from_transcript(event.transcript_path)
        if data_dir is not None:
            self._summaries.set_app_data_dir(data_dir)

        if event.fully_idle or event.termination_reason == "ERROR":
            # Stop means the turn ended cleanly (or errored): prevent WAL lag holding busy.
            self._turn_active = False
            self._turn_from_log = False
            self._waiting_background = False
            self._background_pids.clear()
            if conv_id := (event.conversation_id or self.conversation_id):
                self._observed_db_activity[conv_id] = "busy"
            return

        # Background script/subagent is still active (`fullyIdle: false`): keep busy
        # while detached child scripts spawned since launch or DB `not_fully_idle` stay alive.
        self._turn_from_log = False
        self._waiting_background = True
        if launch.child.poll() is None:
            self._background_pids = (
                proctree.detached_children(launch.child.pid) - self._startup_detached_pids
            )

    def observe_ignored_stop(self, event: StopEvent) -> bool:
        """Record any connection problem on an ignored Stop event; true if turn succeeded."""
        if event.ended_by_hook:
            return False  # no model call was made: it says nothing about the account or the link
        if problem := connection_problem_of(event):
            self._connection_problem = problem
            self._connection_problem_at = time.time()
            return False
        if event.termination_reason != "ERROR":
            self._connection_problem = None
            self._connection_problem_at = 0.0
        return True

    def sync(self, status: SessionStatus | None, *, write: bool, poll_log: bool = True) -> None:
        if status is None:
            return
        if poll_log:
            self.poll_log()
        meta = self._summaries.read(self.conversation_id)
        title = (meta.title if meta is not None else "") or self._fallback_title
        running = status.state == "running"
        turn = self._resolve_activity(
            running, self.conversation_id, meta.activity if meta is not None else None
        )
        activity, subagents = activity_of(turn, self._live) if running else ("idle", 0)
        context = self._context if running else None
        model = self._model or None
        if write:
            status.update_conversation(
                conversation_id=self.conversation_id,
                title=title,
                activity=activity,
                subagents=subagents,
                context=context,
                model=model,
                connection_problem=self._connection_problem,
                connection_problem_at=self._connection_problem_at,
            )
        else:
            status.conversation_id = self.conversation_id
            status.title = title
            status.activity = activity
            status.subagents = subagents
            status.context = context
            if model is not None:
                status.model = model

    def idle(self) -> bool:
        """Whether the session has no turn, background work, subagent or pending question."""
        meta = self._summaries.read(self.conversation_id)
        turn = self._resolve_activity(
            True, self.conversation_id, meta.activity if meta is not None else None
        )
        activity, _ = activity_of(turn, self._live)
        return activity == "idle"

    def _resolve_activity(
        self, running: bool, conversation_id: str, db_activity: TurnActivity | None
    ) -> TurnActivity:
        if not running:
            return "idle"
        if self._background_pids:
            self._background_pids = proctree.live_pids(self._background_pids)
        prev = self._observed_db_activity.get(conversation_id)
        if db_activity is not None:
            self._observed_db_activity[conversation_id] = db_activity
        db_busy = db_activity == "busy"
        if self._turn_from_log or self._background_pids:
            self._turn_active = True
            return "busy"
        if db_busy:
            if prev == "idle":
                self._turn_active = True
            return "busy" if self._turn_active else "idle"
        if self._waiting_background or (db_activity is not None and prev == "busy"):
            self._turn_active = False
            self._waiting_background = False
        return "busy" if self._turn_active else "idle"
