"""A supervised session stays busy while background work, a task or a detached script, runs."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from agylib.accounts import AccountStore
from agylib.catalog import ModelCatalog
from agylib.journal import Journal
from agylib.launch import Anchor
from agylib.selection import Shortfall
from agylib.session_status import SessionStatus
from agylib.supervisor import Supervisor
from tests.support import ACCOUNTS, FAKE_AGY, ONE_GROUP, TEST_SETTINGS, FileKeychain, write_plan


class SupervisorBackgroundBusyTest(unittest.TestCase):
    def test_supervisor_stays_busy_while_background_task_not_fully_idle(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            app_data = tmp / "cli-data"
            db = app_data / "conversation_summaries.db"
            app_data.mkdir(parents=True, exist_ok=True)
            conv_id = "11111111-2222-3333-4444-555555555555"
            with contextlib.closing(sqlite3.connect(db)) as conn, conn:
                conn.execute(
                    "CREATE TABLE conversation_summaries ("
                    "conversation_id TEXT PRIMARY KEY, "
                    "title TEXT NOT NULL DEFAULT '', "
                    "preview TEXT NOT NULL DEFAULT '', "
                    "status TEXT NOT NULL DEFAULT '', "
                    "not_fully_idle NUMERIC NOT NULL DEFAULT 0)"
                )
                # Background script started during the turn: status returned to IDLE,
                # while not_fully_idle stays 1 until the script finishes.
                conn.execute(
                    "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)",
                    (conv_id, "批量提交", "批量提交", "CASCADE_RUN_STATUS_IDLE", 1),
                )

            keychain = FileKeychain(tmp / "keychain.json")
            keychain.seed(ACCOUNTS, live="a@x.com")
            store = AccountStore(keychain, tmp / "slot.lock")
            status_file = tmp / "status.json"
            log_file = tmp / "agy.log"
            seen: list[tuple[str, str]] = []
            timers: list[threading.Timer] = []
            activity_before_finish: list[str] = []

            def finish_background() -> None:
                activity_before_finish.append(session_status.activity)
                with contextlib.closing(sqlite3.connect(db)) as conn, conn:
                    conn.execute(
                        "UPDATE conversation_summaries SET not_fully_idle = 0 "
                        "WHERE conversation_id = ?",
                        (conv_id,),
                    )

            class RecordingStatus(SessionStatus):
                def _write(self) -> None:
                    super()._write()
                    entry = (self.state, self.activity)
                    seen.append(entry)
                    if entry == ("running", "working") and not timers:
                        timer = threading.Timer(0.25, finish_background)
                        timers.append(timer)
                        timer.start()

            # The fake agy's Stop event reports the same model, so model tracking adds no write.
            session_status = RecordingStatus(status_file, "pinned", "gemini-3.8-flash-high")
            plan = write_plan(
                tmp,
                [
                    {
                        "log_lines": [
                            {
                                "after": 0.35,
                                "line": (
                                    "I1125 14:02:26.359 1656 conversation_manager.go:1080] "
                                    f"Forwarding user message to conversation {conv_id} "
                                    "(items=1, media=0)"
                                ),
                            }
                        ],
                        "events": [
                            {
                                "after": 0.50,
                                "reason": "NO_TOOL_CALL",
                                "conversation_id": conv_id,
                                "fully_idle": False,
                            }
                        ],
                        "exit_after": 2.4,
                    }
                ],
            )
            supervisor = Supervisor(
                agy_bin=FAKE_AGY,
                store=store,
                groups=lambda: ONE_GROUP,
                pick=lambda *_: Shortfall(),
                catalog=ModelCatalog,
                journal=Journal(tmp / "journal.log"),
                events_dir=tmp / "events",
                settings=TEST_SETTINGS,
                anchor=Anchor("a@x.com", log_file),
                pinned=True,
                status=session_status,
                say=lambda _: None,
                app_data_dir=app_data,
                initial_conversation_id=conv_id,
            )

            try:
                with mock.patch.dict("os.environ", {"FAKE_AGY_PLAN": str(plan)}):
                    code = supervisor.run([])
            finally:
                for timer in timers:
                    timer.cancel()

            self.assertEqual(code, 0)
            self.assertEqual(activity_before_finish, ["working"])
            self.assertEqual(
                seen,
                [
                    ("starting", "idle"),
                    ("running", "idle"),
                    ("running", "working"),
                    ("running", "idle"),
                ],
            )
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["activity"], "idle")

    def test_supervisor_stays_busy_while_detached_script_runs_after_db_clears(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            app_data = tmp / "cli-data"
            db = app_data / "conversation_summaries.db"
            app_data.mkdir(parents=True, exist_ok=True)
            conv_id = "11111111-2222-3333-4444-555555555555"
            with contextlib.closing(sqlite3.connect(db)) as conn, conn:
                conn.execute(
                    "CREATE TABLE conversation_summaries ("
                    "conversation_id TEXT PRIMARY KEY, "
                    "title TEXT NOT NULL DEFAULT '', "
                    "preview TEXT NOT NULL DEFAULT '', "
                    "status TEXT NOT NULL DEFAULT '', "
                    "not_fully_idle NUMERIC NOT NULL DEFAULT 0)"
                )
                conn.execute(
                    "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)",
                    (conv_id, "批量提交", "批量提交", "CASCADE_RUN_STATUS_IDLE", 1),
                )

            keychain = FileKeychain(tmp / "keychain.json")
            keychain.seed(ACCOUNTS, live="a@x.com")
            store = AccountStore(keychain, tmp / "slot.lock")
            status_file = tmp / "status.json"
            log_file = tmp / "agy.log"
            seen: list[tuple[str, str]] = []
            timers: list[threading.Timer] = []
            busy_after_db_reset: list[str] = []

            def clear_db_early() -> None:
                with contextlib.closing(sqlite3.connect(db)) as conn, conn:
                    conn.execute(
                        "UPDATE conversation_summaries SET not_fully_idle = 0 "
                        "WHERE conversation_id = ?",
                        (conv_id,),
                    )

            def sample_mid_script() -> None:
                busy_after_db_reset.append(session_status.activity)

            class RecordingStatus(SessionStatus):
                def _write(self) -> None:
                    super()._write()
                    entry = (self.state, self.activity)
                    seen.append(entry)
                    if entry == ("running", "working") and not timers:
                        t1 = threading.Timer(0.35, clear_db_early)
                        t2 = threading.Timer(0.55, sample_mid_script)
                        timers.extend([t1, t2])
                        t1.start()
                        t2.start()

            # The fake agy's Stop event reports the same model, so model tracking adds no write.
            session_status = RecordingStatus(status_file, "pinned", "gemini-3.8-flash-high")
            plan = write_plan(
                tmp,
                [
                    {
                        "log_lines": [
                            {
                                "after": 0.45,
                                "line": (
                                    "I1125 14:47:28.359 1656 conversation_manager.go:1080] "
                                    f"Forwarding user message to conversation {conv_id} "
                                    "(items=1, media=0)"
                                ),
                            }
                        ],
                        "detached_helpers": [{"after": 0.55, "duration": 1.3}],
                        "events": [
                            {
                                "after": 0.65,
                                "reason": "NO_TOOL_CALL",
                                "conversation_id": conv_id,
                                "fully_idle": False,
                            }
                        ],
                        "exit_after": 2.2,
                    }
                ],
            )
            supervisor = Supervisor(
                agy_bin=FAKE_AGY,
                store=store,
                groups=lambda: ONE_GROUP,
                pick=lambda *_: Shortfall(),
                catalog=ModelCatalog,
                journal=Journal(tmp / "journal.log"),
                events_dir=tmp / "events",
                settings=TEST_SETTINGS,
                anchor=Anchor("a@x.com", log_file),
                pinned=True,
                status=session_status,
                say=lambda _: None,
                app_data_dir=app_data,
                initial_conversation_id=conv_id,
            )

            try:
                with mock.patch.dict("os.environ", {"FAKE_AGY_PLAN": str(plan)}):
                    code = supervisor.run([])
            finally:
                for timer in timers:
                    timer.cancel()

            self.assertEqual(code, 0)
            # Even though DB cleared not_fully_idle=0 at +0.35s, the detached script is still
            # alive at +0.55s (~1.00s), so activity stays working until it exits at ~1.85s.
            self.assertEqual(busy_after_db_reset, ["working"])
            self.assertEqual(
                seen,
                [
                    ("starting", "idle"),
                    ("running", "idle"),
                    ("running", "working"),
                    ("running", "idle"),
                ],
            )
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["activity"], "idle")


if __name__ == "__main__":
    unittest.main()
