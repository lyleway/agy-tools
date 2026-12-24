"""A session's live status, kept in one small JSON file for the desktop app to watch.

[INPUT] 无项目内依赖
[OUTPUT]
- SessionStatus: 状态变化时原子写文件
- SessionState / SessionActivity: 会话所处的阶段与此刻在做什么
- ContextUsage: 会话占用的上下文，及 agy 自动压缩的长度
[POS] 会话状态文件。把一个会话的实时状态写成小 JSON 文件，供桌面应用监视。
"""

from __future__ import annotations

import contextlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

SessionState = Literal["starting", "running", "switching", "exhausted", "failed"]
SessionMode = Literal["pinned", "auto"]
# What a running session is doing, as the user would put it: working, or waiting for an approval
# (`confirm`), an answer (`input`) or a review (`review`), `subagent` when only a subagent runs.
SessionActivity = Literal[
    "starting", "idle", "working", "subagent", "confirm", "input", "review", "error"
]
ConnectionProblem = Literal["auth", "network"]


class _UnsetType:
    pass


_UNSET = _UnsetType()


@dataclass(frozen=True)
class ContextUsage:
    """The prompt tokens the last model request reported, against the length agy compacts it at."""

    used: int
    compacts_at: int
    window: int  # of the model; 0 when agy does not say


@dataclass
class SessionStatus:
    """Written atomically on every change; `message` is text meant for the user."""

    path: Path
    mode: SessionMode
    model: str
    account: str = ""
    state: SessionState = "starting"
    conversation_id: str = ""
    title: str = ""
    activity: SessionActivity = "idle"
    subagents: int = 0  # how many run, whatever the session is doing
    message: str = ""
    connection_problem: ConnectionProblem | None = None
    connection_problem_at: float = 0.0
    context: ContextUsage | None = None

    def set(
        self,
        state: SessionState,
        message: str = "",
        *,
        account: str | None = None,
        conversation_id: str | None = None,
        title: str | None = None,
        activity: SessionActivity | None = None,
    ) -> None:
        self.state = state
        self.message = message
        if account is not None:
            self.account = account
        if conversation_id is not None:
            self.conversation_id = conversation_id
        if title is not None:
            self.title = title
        if activity is not None:
            self.activity = activity
        elif state != "running":
            self.activity = "idle"
        if state != "running":
            self.subagents = 0
            self.context = None
            self.connection_problem = None
            self.connection_problem_at = 0.0
        self._write()

    def update_conversation(
        self,
        *,
        conversation_id: str | None = None,
        title: str | None = None,
        activity: SessionActivity | None = None,
        subagents: int | None = None,
        context: ContextUsage | _UnsetType | None = _UNSET,
        model: str | None = None,
        message: str | None = None,
        connection_problem: ConnectionProblem | _UnsetType | None = _UNSET,
        connection_problem_at: float | None = None,
    ) -> None:
        """Update conversation metadata and write only if a tracked field changed."""
        changed = False
        if conversation_id is not None and conversation_id != self.conversation_id:
            self.conversation_id = conversation_id
            changed = True
        if model is not None and model != self.model:
            self.model = model
            changed = True
        if title is not None and title != self.title:
            self.title = title
            changed = True
        if message is not None and message != self.message:
            self.message = message
            changed = True
        if activity is not None and activity != self.activity:
            self.activity = activity
            changed = True
        if subagents is not None and subagents != self.subagents:
            self.subagents = subagents
            changed = True
        if not isinstance(context, _UnsetType) and context != self.context:
            self.context = context
            changed = True
        if not isinstance(connection_problem, _UnsetType):
            next_at = (
                (connection_problem_at if connection_problem_at is not None else time.time())
                if connection_problem is not None
                else 0.0
            )
            if (
                connection_problem != self.connection_problem
                or next_at != self.connection_problem_at
            ):
                self.connection_problem = connection_problem
                self.connection_problem_at = next_at
                changed = True
        if changed:
            self._write()

    def _write(self) -> None:
        payload: dict[str, object] = {
            "mode": self.mode,
            "model": self.model,
            "account": self.account,
            "state": self.state,
            "conversation_id": self.conversation_id,
            "title": self.title,
            "activity": self.activity,
            "subagents": self.subagents,
            "message": self.message,
            "updated_at": time.time(),
        }
        if self.context is not None:
            payload["context"] = asdict(self.context)
        if self.connection_problem is not None:
            payload["connection_problem"] = self.connection_problem
            payload["connection_problem_at"] = self.connection_problem_at
        # A status that cannot be written must not take the session down with it.
        with contextlib.suppress(OSError):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            temp.replace(self.path)
