"""Delete one conversation's local agy data and attribution records.

A conversation lives in several places: its SQLite database under `conversations/`, its
transcript folder under `brain/`, a row in `conversation_summaries.db`, account attribution in
`usage-accounts.jsonl`, and cached totals in the usage ledger. Removing a tab alone leaves all of
those on disk; this module removes them together.

[INPUT]
- agylib.conversation_meta::valid_conversation_id (POS: 对话元数据)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.stats_refresh::StatsSettings, forget_database (POS: 用量账本的刷新)
- agylib.usage_accounts::AccountJournal (POS: 用量账号归属)
[OUTPUT]
- ConversationDeleteError: 删除会话失败时给用户看的说明
- delete_conversation: 删除指定对话的本地数据库、转录、摘要、归属与账本记录
[POS] 对话删除。把一次会话在磁盘上的对话库、转录目录、摘要行和用量归属一并清掉，避免只删标签
      却残留数据。
"""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
from pathlib import Path

from agylib.conversation_meta import valid_conversation_id
from agylib.errors import UserFacingError
from agylib.stats_refresh import StatsSettings, forget_database
from agylib.usage_accounts import AccountJournal

_SUMMARIES_DB = "conversation_summaries.db"
_SQLITE_TIMEOUT_SECONDS = 2.0


class ConversationDeleteError(UserFacingError):
    """The conversation could not be fully removed from disk."""


def _remove_summary(cli_data_dir: Path, conversation_id: str) -> bool:
    """Delete the conversation's row from agy's summary database, when it exists."""
    path = cli_data_dir / _SUMMARIES_DB
    if not path.is_file():
        return False
    try:
        with sqlite3.connect(path, timeout=_SQLITE_TIMEOUT_SECONDS) as conn:
            conn.execute("PRAGMA busy_timeout = 2000")
            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                "AND name = 'conversation_summaries'"
            ).fetchone()
            if table is None:
                return False
            cursor = conn.execute(
                "DELETE FROM conversation_summaries WHERE conversation_id = ?",
                (conversation_id,),
            )
            conn.commit()
            return cursor.rowcount > 0
    except sqlite3.Error as exc:
        raise ConversationDeleteError("没能清理对话列表，请稍后重试", str(exc)) from exc


def _remove_path(path: Path) -> bool:
    """Remove one conversation file or transcript folder; True when something was removed."""
    try:
        if path.is_symlink() or path.is_file():
            path.unlink()
            return True
        if path.is_dir():
            shutil.rmtree(path)
            return True
    except OSError as exc:
        raise ConversationDeleteError("没能删除会话文件，请稍后重试", str(exc)) from exc
    return False


def delete_conversation(
    conversation_id: str,
    *,
    cli_data_dir: Path,
    stats: StatsSettings,
) -> bool:
    """Remove every local trace of `conversation_id`; True when any stored data was removed.

    Raises ConversationDeleteError when a required cleanup step fails, so the app never reports
    a successful deletion while the conversation database or attribution is still present.
    """
    if not valid_conversation_id(conversation_id):
        raise ConversationDeleteError("会话编号无效，不能删除")
    if not AccountJournal(stats.accounts_file).forget(conversation_id):
        raise ConversationDeleteError("没能清理用量归属记录，请稍后重试")
    deleted = _remove_summary(cli_data_dir, conversation_id)
    database = cli_data_dir / "conversations" / f"{conversation_id}.db"
    for path in (
        database,
        database.with_name(f"{database.name}-wal"),
        database.with_name(f"{database.name}-shm"),
        database.with_name(f"{database.name}-journal"),
        cli_data_dir / "brain" / conversation_id,
    ):
        deleted = _remove_path(path) or deleted
    with contextlib.suppress(OSError):
        forget_database(stats, database)
    return deleted
