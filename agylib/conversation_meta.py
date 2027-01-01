"""Track a session's active conversation id, title, and live run state.

[INPUT]
- agylib.events::ConnectionProblem (POS: 钩子事件解析)
[OUTPUT]
- TurnActivity: 对话库说的忙闲
- ConversationLogTail: 增量追踪 agy 日志里的当前对话 id 与数据目录
- ConversationMeta / RecentConversation: 对话摘要库里的标题、运行状态与最近活跃时间
- SummaryReader: 只读查询 agy 的对话摘要库取得标题与运行态，或列出最近对话
- valid_conversation_id: 校验对话编号，防止路径越界
- latest_conversation_model: 从对话 transcript 尾部找出最后一次运行使用的模型
- app_data_dir_from_transcript / normalize_title: 路径推导与标题规范化
[POS] 对话元数据。从 agy 启动日志与本地只读摘要库读取会话的对话 id、标题与执行状态。
"""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlparse

from agylib.events import ConnectionProblem

_ACTIVE_CONVERSATION = re.compile(r"(?:Created|Streaming) conversation ([0-9a-fA-F-]+)\b")
_APP_DATA_DIR = re.compile(r"CLI app data directory:\s*(.+)")
_SELECTED_MODEL = re.compile(r'Propagating selected model override to backend: label="([^"]+)"')
_CONVERSATION_ID = re.compile(r"^[0-9A-Za-z_-]+$")
_TRANSCRIPT_CHUNK_BYTES = 512 * 1024
_TRANSCRIPT_MAX_SCAN = 4 * 1024 * 1024
# Only match agy's Go glog error lines (E...) so user input (I... input_loop.go) is never misread.
_GO_ERROR_LINE = re.compile(r"^E\d{4}\s+\d{2}:\d{2}:\d{2}\.\d+\s+\d+\s+\S+\.go:\d+\]\s*(.+)")
_LOG_AUTH_401 = re.compile(
    r"(?:Unauthenticated,\s*HTTP\s*401|UNAUTHENTICATED\s*\(code\s*401\))",
    re.IGNORECASE,
)
_LOG_ELIGIBILITY_NET = re.compile(
    r"(?:Eligibility check failed|failed to get load code assist response:\s*(?:Post|Get)\b)",
    re.IGNORECASE,
)
_LOG_STREAM_SUCCESS = re.compile(
    r"^I\d{4}\s+\d{2}:\d{2}:\d{2}\.\d+\s+\d+\s+http_helpers\.go:\d+\]\s+URL:\s+\S+:streamGenerateContent\b.*\bResponseID:\s*\S+",
)
_LOG_TURN_START = re.compile(
    r"^I\d{4}\s+\d{2}:\d{2}:\d{2}\.\d+\s+\d+\s+"
    r"(?:conversation_manager\.go:\d+\]\s+Forwarding user message to conversation\b|"
    r"server\.go:\d+\]\s+Sending user message to conversation\b|"
    r"http_helpers\.go:\d+\]\s+URL:\s+\S+:streamGenerateContent\b)",
)
_RUNNING_STATUSES = frozenset({"CASCADE_RUN_STATUS_RUNNING", "CASCADE_RUN_STATUS_BUSY"})
_SQLITE_TIMEOUT_SECONDS = 0.05
_SUMMARIES_DB = "conversation_summaries.db"

# Whether the conversation database says the agent runs a turn.
TurnActivity = Literal["idle", "busy"]


@dataclass(frozen=True)
class ConversationMeta:
    title: str
    activity: TurnActivity


@dataclass(frozen=True)
class RecentConversation:
    conversation_id: str
    title: str
    cwd: str
    updated_at: float

    def to_json(self) -> dict[str, object]:
        return {
            "conversation_id": self.conversation_id,
            "title": self.title,
            "cwd": self.cwd,
            "updated_at": self.updated_at,
        }


def normalize_title(raw: str) -> str:
    """Collapse multi-line prompts or whitespace into one clean line for sidebar display."""
    return " ".join(raw.split())


def valid_conversation_id(conversation_id: str) -> bool:
    """Whether `conversation_id` is a safe conversation identifier for file paths."""
    return bool(_CONVERSATION_ID.fullmatch(conversation_id))


def app_data_dir_from_transcript(transcript_path: str) -> Path | None:
    """Derive `<app_data_dir>` from `<app_data_dir>/brain/<id>/.system_generated/...`."""
    if not transcript_path:
        return None
    path = Path(transcript_path)
    for parent in path.parents:
        if parent.name == "brain" and parent.parent != parent:
            return parent.parent
    return None


def _model_of_transcript_line(line: bytes) -> str:
    if b'"model"' not in line:
        return ""
    try:
        payload: object = json.loads(line)
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    model = payload.get("model")
    return model if isinstance(model, str) else ""


def latest_conversation_model(app_data_dir: Path | None, conversation_id: str) -> str:
    """The model the last recorded turn of `conversation_id` ran on, or "" when unknown.

    Reads the conversation's transcript from its end in chunks, so a large conversation is not
    loaded whole just to know which model it last used.
    """
    if app_data_dir is None or not valid_conversation_id(conversation_id):
        return ""
    logs = app_data_dir / "brain" / conversation_id / ".system_generated" / "logs"
    path = next(
        (p for p in (logs / "transcript.jsonl", logs / "transcript_full.jsonl") if p.is_file()),
        None,
    )
    if path is None:
        return ""
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            pos = handle.tell()
            tail = b""
            scanned = 0
            while pos > 0 and scanned < _TRANSCRIPT_MAX_SCAN:
                start = max(0, pos - _TRANSCRIPT_CHUNK_BYTES)
                handle.seek(start)
                piece = handle.read(pos - start)
                pos = start
                scanned += len(piece)
                lines = (piece + tail).split(b"\n")
                tail = lines[0] if pos > 0 else b""
                for line in reversed(lines[1:] if pos > 0 else lines):
                    if model := _model_of_transcript_line(line):
                        return model
            return _model_of_transcript_line(tail)
    except OSError:
        return ""


class ConversationLogTail:
    """Incrementally reads an agy `--log-file` for conversation id and structured runtime errors."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._offset = 0
        self._inode: int | None = None
        self.app_data_dir: Path | None = None
        self._connection_problem: ConnectionProblem | None = None
        self._problem_changed = False
        self._turn_started = False
        self._selected_model: str | None = None

    def take_problem_update(self) -> tuple[bool, ConnectionProblem | None]:
        """Return `(changed, problem)` observed since the previous call."""
        changed = self._problem_changed
        self._problem_changed = False
        return (changed, self._connection_problem)

    def take_turn_started(self) -> bool:
        """Return whether a user turn or model stream began since the previous call."""
        started = self._turn_started
        self._turn_started = False
        return started

    def take_selected_model(self) -> str | None:
        """Return the newest selected-model label observed since the previous call."""
        selected = self._selected_model
        self._selected_model = None
        return selected

    def poll(self) -> str | None:
        """Return the latest conversation id reported since the previous poll, if any."""
        try:
            st = self._path.stat()
            if (self._inode is not None and st.st_ino != self._inode) or st.st_size < self._offset:
                self._offset = 0
                self._turn_started = False
                self._selected_model = None
                if self._connection_problem is not None:
                    self._connection_problem = None
                    self._problem_changed = True
            self._inode = st.st_ino
            with self._path.open("rb") as handle:
                handle.seek(self._offset)
                chunk = handle.read()
        except OSError:
            return None
        complete = chunk.rfind(b"\n") + 1
        if complete <= 0:
            return None
        self._offset += complete
        latest: str | None = None
        selected: str | None = None
        for line in chunk[:complete].decode("utf-8", "replace").splitlines():
            if self.app_data_dir is None:
                dir_match = _APP_DATA_DIR.search(line)
                if dir_match:
                    candidate = dir_match.group(1).strip()
                    if candidate:
                        self.app_data_dir = Path(candidate)
            conv_match = _ACTIVE_CONVERSATION.search(line)
            if conv_match:
                latest = conv_match.group(1)
            if model_match := _SELECTED_MODEL.search(line):
                selected = model_match.group(1)
            if _LOG_TURN_START.match(line):
                self._turn_started = True
            if err_match := _GO_ERROR_LINE.match(line):
                msg = err_match.group(1)
                if _LOG_AUTH_401.search(msg):
                    self._connection_problem = "auth"
                    self._problem_changed = True
                elif _LOG_ELIGIBILITY_NET.search(msg):
                    self._connection_problem = "network"
                    self._problem_changed = True
            elif self._connection_problem is not None and _LOG_STREAM_SUCCESS.match(line):
                self._connection_problem = None
                self._problem_changed = True
        if selected is not None:
            self._selected_model = selected
        return latest


def _stat_stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _parse_workspace_cwd(raw_uris: object) -> str:
    if not isinstance(raw_uris, str) or not raw_uris:
        return ""
    try:
        parsed: object = json.loads(raw_uris)
    except ValueError:
        return ""
    if not isinstance(parsed, list):
        return ""
    for item in parsed:
        if isinstance(item, str) and item.startswith("file://"):
            return unquote(urlparse(item).path)
    return ""


def _parse_timestamp(raw_time: object) -> float:
    if not isinstance(raw_time, str) or not raw_time:
        return 0.0
    text = raw_time.strip()
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    with contextlib.suppress(ValueError):
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return 0.0


class SummaryReader:
    """Reads `conversation_summaries.db` in read-only mode, skipping I/O when unchanged."""

    def __init__(self, app_data_dir: Path | None = None) -> None:
        self._app_data_dir = app_data_dir
        self._cached_stamp: tuple[object, ...] | None = None
        self._cached_meta: ConversationMeta | None = None

    def set_app_data_dir(self, directory: Path) -> None:
        if self._app_data_dir != directory:
            self._app_data_dir = directory
            self._cached_stamp = None

    def recent(self, limit: int = 20) -> list[RecentConversation]:
        if limit <= 0 or self._app_data_dir is None:
            return []
        db_path = self._app_data_dir / _SUMMARIES_DB
        if not db_path.is_file():
            return []
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        with contextlib.suppress(sqlite3.Error, OSError):
            with contextlib.closing(
                sqlite3.connect(uri, uri=True, timeout=_SQLITE_TIMEOUT_SECONDS)
            ) as conn:
                columns = {
                    str(col[1])
                    for col in conn.execute("PRAGMA table_info(conversation_summaries)").fetchall()
                }
                if "conversation_id" not in columns:
                    return []
                workspace_col = "workspace_uris" if "workspace_uris" in columns else "''"
                time_col = "last_modified_time" if "last_modified_time" in columns else "''"
                where = "WHERE killed = 0" if "killed" in columns else ""
                order = (
                    "ORDER BY last_modified_time DESC" if "last_modified_time" in columns else ""
                )
                rows = conn.execute(
                    f"SELECT conversation_id, title, preview, {workspace_col}, {time_col} "
                    f"FROM conversation_summaries {where} {order} LIMIT ?",
                    (limit * 2,),
                ).fetchall()
            items: list[RecentConversation] = []
            for conv_id, raw_title, raw_preview, raw_uris, raw_time in rows:
                cid = str(conv_id or "").strip()
                title = normalize_title(str(raw_title or "")) or normalize_title(
                    str(raw_preview or "")
                )
                if not cid or not title:
                    continue
                items.append(
                    RecentConversation(
                        conversation_id=cid,
                        title=title,
                        cwd=_parse_workspace_cwd(raw_uris),
                        updated_at=_parse_timestamp(raw_time),
                    )
                )
                if len(items) >= limit:
                    break
            return items
        return []

    def read(self, conversation_id: str) -> ConversationMeta | None:
        if not conversation_id or self._app_data_dir is None:
            return None
        db_path = self._app_data_dir / _SUMMARIES_DB
        db_stamp = _stat_stamp(db_path)
        if db_stamp is None:
            return None
        wal_stamp = _stat_stamp(db_path.with_name(f"{db_path.name}-wal"))
        stamp = (db_path, db_stamp, wal_stamp, conversation_id)
        if stamp == self._cached_stamp:
            return self._cached_meta
        ok, meta = self._query(db_path, conversation_id)
        if not ok:
            if self._cached_stamp is not None and self._cached_stamp[3] == conversation_id:
                return self._cached_meta
            return None
        self._cached_stamp = stamp
        self._cached_meta = meta
        return meta

    def _query(self, db_path: Path, conversation_id: str) -> tuple[bool, ConversationMeta | None]:
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        with contextlib.suppress(sqlite3.Error, OSError):
            with contextlib.closing(
                sqlite3.connect(uri, uri=True, timeout=_SQLITE_TIMEOUT_SECONDS)
            ) as conn:
                columns = {
                    str(col[1])
                    for col in conn.execute("PRAGMA table_info(conversation_summaries)").fetchall()
                }
                if "conversation_id" not in columns:
                    return (True, None)
                idle_col = "not_fully_idle" if "not_fully_idle" in columns else "0"
                row = conn.execute(
                    f"SELECT title, preview, status, {idle_col} FROM conversation_summaries "
                    "WHERE conversation_id = ? LIMIT 1",
                    (conversation_id,),
                ).fetchone()
            if row is None:
                return (True, None)
            raw_title, raw_preview, raw_status, raw_not_fully_idle = row
            title = normalize_title(str(raw_title or "")) or normalize_title(str(raw_preview or ""))
            is_busy = str(raw_status or "") in _RUNNING_STATUSES or bool(raw_not_fully_idle)
            activity: TurnActivity = "busy" if is_busy else "idle"
            return (True, ConversationMeta(title=title, activity=activity))
        return (False, None)
