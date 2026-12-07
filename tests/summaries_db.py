"""A conversation summaries database as agy keeps it, for tests that read or change one."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path


def create_summaries_db(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    db_path = directory / "conversation_summaries.db"
    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS conversation_summaries ("
            "conversation_id TEXT PRIMARY KEY, "
            "title TEXT NOT NULL DEFAULT '', "
            "preview TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT '')"
        )
    return db_path


def upsert_summary(db_path: Path, conv_id: str, title: str, preview: str, status: str) -> None:
    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "INSERT OR REPLACE INTO conversation_summaries "
            "(conversation_id, title, preview, status) VALUES (?, ?, ?, ?)",
            (conv_id, title, preview, status),
        )
