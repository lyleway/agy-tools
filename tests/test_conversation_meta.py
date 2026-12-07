"""Tracking active conversation ids, titles, and activity from agy logs and summaries DB."""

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
from agylib.conversation_meta import (
    ConversationLogTail,
    ConversationMeta,
    SummaryReader,
    app_data_dir_from_transcript,
)
from agylib.journal import Journal
from agylib.launch import Anchor
from agylib.selection import Shortfall
from agylib.session_status import SessionStatus
from agylib.supervisor import Supervisor
from tests.support import ACCOUNTS, FAKE_AGY, ONE_GROUP, TEST_SETTINGS, FileKeychain, write_plan


def _create_summaries_db(directory: Path) -> Path:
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


def _upsert_summary(db_path: Path, conv_id: str, title: str, preview: str, status: str) -> None:
    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "INSERT OR REPLACE INTO conversation_summaries "
            "(conversation_id, title, preview, status) VALUES (?, ?, ?, ?)",
            (conv_id, title, preview, status),
        )


class ConversationLogTailTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.log = Path(self._tmp.name) / "agy.log"

    def test_ignores_reconcile_noise_and_tracks_latest_conversation(self) -> None:
        tail = ConversationLogTail(self.log)
        self.assertIsNone(tail.poll())

        self.log.write_text(
            "I1124 09:29:52 common.go:215] CLI app data directory: /tmp/agy-cli\n"
            "E1124 09:29:52 errorreport.go:282] [Summaries] failed to generate summary for "
            "00000000-0000-0000-0000-000000000001 while reconciling\n",
            encoding="utf-8",
        )
        self.assertIsNone(tail.poll())
        self.assertEqual(tail.app_data_dir, Path("/tmp/agy-cli"))

        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(
                "I1124 09:30:18 server.go:1269] Created conversation "
                "11111111-2222-3333-4444-555555555555\n"
                "I1124 09:31:00 conversation_manager.go:1269] Streaming conversation "
                "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\n"
            )
        self.assertEqual(tail.poll(), "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        self.assertIsNone(tail.poll())

    def test_handles_partial_lines_and_truncation(self) -> None:
        tail = ConversationLogTail(self.log)
        self.log.write_text(
            "I1124 09:30:18 server.go:1269] noise before Created conversation "
            "11111111-1111-1111-1111-111111111111",
            encoding="utf-8",
        )
        self.assertIsNone(tail.poll())
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write("\n")
        self.assertEqual(tail.poll(), "11111111-1111-1111-1111-111111111111")

        # Truncated file (shorter than previous offset) resets offset cleanly.
        self.log.write_text(
            "Streaming conversation 22222222-2222-2222-2222-222222222222\n",
            encoding="utf-8",
        )
        self.assertEqual(tail.poll(), "22222222-2222-2222-2222-222222222222")

    def test_detects_structured_runtime_errors_only_and_clears_on_stream_success(self) -> None:
        tail = ConversationLogTail(self.log)
        # User input or pre-auth startup warnings must never trigger connection errors.
        self.log.write_text(
            "I1124 18:29:47.503784 1424 input_loop.go:104] HandleUserInput called with text: "
            '"UNAUTHENTICATED (code 401) Eligibility check failed: EOF"\n'
            "W1125 11:42:54.040732 11 cache.go:169] Cache(loadCodeAssistResponse): "
            "Singleflight refresh failed: error getting token source: "
            "You are not logged into Antigravity.\n",
            encoding="utf-8",
        )
        tail.poll()
        self.assertEqual(tail.take_problem_update(), (False, None))

        # Real Go errorreport.go 401 triggers auth failure.
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(
                "E1124 13:59:48.760756 870776 errorreport.go:282] agent executor error: "
                "generating and executing: transport error (Unauthenticated, HTTP 401): "
                "Request had invalid authentication credentials.\n"
            )
        tail.poll()
        self.assertEqual(tail.take_problem_update(), (True, "auth"))

        # Subsequent stream response with ResponseID clears transient auth failure.
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(
                "I1124 14:04:36.004217 1109001 http_helpers.go:748] "
                "URL: https://daily-cloudcode-pa.googleapis.com/"
                "v1internal:streamGenerateContent?alt=sse "
                "Trace: 0x123 ResponseID: resp-ok-1\n"
            )
        tail.poll()
        self.assertEqual(tail.take_problem_update(), (True, None))

        # Real loadCodeAssist EOF error triggers network failure.
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(
                "E1122 17:59:26.469701 208 errorreport.go:282] "
                "failed to get load code assist response: "
                'Post "https://daily-cloudcode-pa.googleapis.com/v1internal:loadCodeAssist": EOF\n'
            )
        tail.poll()
        self.assertEqual(tail.take_problem_update(), (True, "network"))

    def test_detects_turn_start_on_dispatched_message_or_stream_only(self) -> None:
        tail = ConversationLogTail(self.log)
        self.log.write_text(
            "I1125 13:30:00.000000 100 server.go:3528] GetConversationDetail: "
            "found conversation 11111111-2222-3333-4444-555555555555 (active=false)\n"
            "I1125 13:30:00.001000 100 conversation_manager.go:1282] Streaming conversation "
            "11111111-2222-3333-4444-555555555555\n"
            "I1125 13:30:02.000000 100 input_loop.go:104] "
            'HandleUserInput called with text: "/help"\n',
            encoding="utf-8",
        )
        self.assertEqual(tail.poll(), "11111111-2222-3333-4444-555555555555")
        self.assertFalse(tail.take_turn_started())

        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(
                "I1125 13:30:17.911515 1259 conversation_manager.go:1080] "
                "Forwarding user message to conversation "
                "11111111-2222-3333-4444-555555555555 (items=1, media=0)\n"
            )
        tail.poll()
        self.assertTrue(tail.take_turn_started())
        self.assertFalse(tail.take_turn_started())


class SummaryReaderTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_reads_title_preview_fallback_and_activity_with_cache(self) -> None:
        db = _create_summaries_db(self.root)
        _upsert_summary(db, "c1", "", "修复\n  登录态问题", "CASCADE_RUN_STATUS_RUNNING")

        reader = SummaryReader(self.root)
        self.assertEqual(reader.read(""), None)
        self.assertEqual(reader.read("c1"), ConversationMeta("修复 登录态问题", "busy"))

        # Unchanged file stamp skips opening SQLite again.
        with mock.patch("agylib.conversation_meta.sqlite3.connect") as connect:
            self.assertEqual(reader.read("c1"), ConversationMeta("修复 登录态问题", "busy"))
            connect.assert_not_called()

        # Updated DB transitions to formal title and idle state.
        _upsert_summary(db, "c1", "修复登录态", "修复\n  登录态问题", "CASCADE_RUN_STATUS_IDLE")
        self.assertEqual(reader.read("c1"), ConversationMeta("修复登录态", "idle"))

    def test_missing_or_corrupt_db_degrades_gracefully(self) -> None:
        reader = SummaryReader(self.root)
        self.assertIsNone(reader.read("c1"))
        (self.root / "conversation_summaries.db").write_text("not sqlite", encoding="utf-8")
        self.assertIsNone(reader.read("c1"))

    def test_derives_app_data_dir_from_transcript_path(self) -> None:
        path = "/Users/u/.gemini/antigravity-cli/brain/abc/.system_generated/logs/transcript.jsonl"
        self.assertEqual(
            app_data_dir_from_transcript(path), Path("/Users/u/.gemini/antigravity-cli")
        )
        self.assertIsNone(app_data_dir_from_transcript(""))

    def test_recent_conversations_decodes_workspaces_and_skips_killed(self) -> None:
        db_path = self.root / "conversation_summaries.db"
        with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE conversation_summaries ("
                "conversation_id TEXT PRIMARY KEY, "
                "title TEXT NOT NULL DEFAULT '', "
                "preview TEXT NOT NULL DEFAULT '', "
                "workspace_uris TEXT NOT NULL DEFAULT '', "
                "killed INTEGER NOT NULL DEFAULT 0, "
                "last_modified_time TEXT NOT NULL DEFAULT '')"
            )
            conn.execute(
                "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "c-old",
                    "旧会话",
                    "旧会话",
                    '["file:///Users/me/old%20dir"]',
                    0,
                    "2026-11-24 01:00:00+00:00",
                ),
            )
            conn.execute(
                "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "c-killed",
                    "已删除",
                    "已删除",
                    '["file:///Users/me/gone"]',
                    1,
                    "2026-11-24 03:00:00+00:00",
                ),
            )
            conn.execute(
                "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "c-new",
                    "",
                    "最新问题",
                    '["file:///Users/me/work"]',
                    0,
                    "2026-11-24 02:00:00+00:00",
                ),
            )

        items = SummaryReader(self.root).recent(limit=10)
        self.assertEqual([item.conversation_id for item in items], ["c-new", "c-old"])
        self.assertEqual(items[0].title, "最新问题")
        self.assertEqual(items[0].cwd, "/Users/me/work")
        self.assertEqual(items[1].cwd, "/Users/me/old dir")
        self.assertGreater(items[0].updated_at, items[1].updated_at)


class SupervisorMetaSyncTest(unittest.TestCase):
    def test_supervisor_ignores_stale_running_status_without_live_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            app_data = tmp / "cli-data"
            db = _create_summaries_db(app_data)
            conv_id = "11111111-2222-3333-4444-555555555555"
            _upsert_summary(
                db, conv_id, "优化左侧会话列表", "优化左侧会话列表", "CASCADE_RUN_STATUS_RUNNING"
            )

            keychain = FileKeychain(tmp / "keychain.json")
            keychain.seed(ACCOUNTS, live="a@x.com")
            store = AccountStore(keychain, tmp / "slot.lock")
            status_file = tmp / "status.json"
            log_file = tmp / "agy.log"
            plan = write_plan(
                tmp,
                [
                    {
                        "log_lines": [
                            {
                                "after": 0.05,
                                "line": (
                                    "I1125 13:30:00.000 100 server.go:3528] "
                                    f"GetConversationDetail: found conversation {conv_id} "
                                    "(active=false)"
                                ),
                            },
                            {
                                "after": 0.06,
                                "line": (
                                    "I1125 13:30:00.001 100 conversation_manager.go:1282] "
                                    f"Streaming conversation {conv_id}"
                                ),
                            },
                        ],
                        "exit_after": 0.35,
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
                status=SessionStatus(status_file, "pinned", ""),
                say=lambda _: None,
                app_data_dir=app_data,
                initial_conversation_id=conv_id,
            )
            with mock.patch.dict("os.environ", {"FAKE_AGY_PLAN": str(plan)}):
                code = supervisor.run([])

            self.assertEqual(code, 0)
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["conversation_id"], conv_id)
            self.assertEqual(payload["title"], "优化左侧会话列表")
            self.assertEqual(payload["activity"], "idle")

    def test_supervisor_tracks_live_turn_busy_even_when_db_stays_idle_and_clears_on_stop(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            app_data = tmp / "cli-data"
            db = _create_summaries_db(app_data)
            conv_id = "11111111-2222-3333-4444-555555555555"
            _upsert_summary(
                db, conv_id, "优化左侧会话列表", "优化左侧会话列表", "CASCADE_RUN_STATUS_IDLE"
            )

            keychain = FileKeychain(tmp / "keychain.json")
            keychain.seed(ACCOUNTS, live="a@x.com")
            store = AccountStore(keychain, tmp / "slot.lock")
            status_file = tmp / "status.json"
            log_file = tmp / "agy.log"
            seen: list[tuple[str, str]] = []

            class RecordingStatus(SessionStatus):
                def _write(self) -> None:
                    super()._write()
                    seen.append((self.state, self.activity))

            session_status = RecordingStatus(status_file, "pinned", "")
            plan = write_plan(
                tmp,
                [
                    {
                        "log_lines": [
                            {
                                "after": 0.25,
                                "line": (
                                    "I1125 13:51:38.358599 1610 conversation_manager.go:1080] "
                                    f"Forwarding user message to conversation {conv_id} "
                                    "(items=1, media=0)"
                                ),
                            }
                        ],
                        "events": [
                            {
                                "after": 1.4,
                                "reason": "NO_TOOL_CALL",
                                "conversation_id": conv_id,
                            }
                        ],
                        "exit_after": 1.8,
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
            with mock.patch.dict("os.environ", {"FAKE_AGY_PLAN": str(plan)}):
                code = supervisor.run([])

            self.assertEqual(code, 0)
            self.assertIn(("running", "busy"), seen)
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["activity"], "idle")

    def test_summary_reader_handles_busy_enum_and_transient_sqlite_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db = _create_summaries_db(root)
            _upsert_summary(db, "c-busy", "执行任务", "执行任务", "CASCADE_RUN_STATUS_BUSY")
            reader = SummaryReader(root)
            meta = reader.read("c-busy")
            self.assertEqual(meta, ConversationMeta("执行任务", "busy"))

            _upsert_summary(db, "c-busy", "执行任务2", "执行任务2", "CASCADE_RUN_STATUS_IDLE")
            with mock.patch(
                "agylib.conversation_meta.sqlite3.connect",
                side_effect=sqlite3.OperationalError("locked"),
            ):
                self.assertEqual(reader.read("c-busy"), meta)

            self.assertEqual(reader.read("c-busy"), ConversationMeta("执行任务2", "idle"))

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
                    if entry == ("running", "busy") and not timers:
                        timer = threading.Timer(0.25, finish_background)
                        timers.append(timer)
                        timer.start()

            session_status = RecordingStatus(status_file, "pinned", "")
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
            self.assertEqual(activity_before_finish, ["busy"])
            self.assertEqual(
                seen,
                [
                    ("starting", "idle"),
                    ("running", "idle"),
                    ("running", "busy"),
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
                    if entry == ("running", "busy") and not timers:
                        t1 = threading.Timer(0.35, clear_db_early)
                        t2 = threading.Timer(0.55, sample_mid_script)
                        timers.extend([t1, t2])
                        t1.start()
                        t2.start()

            session_status = RecordingStatus(status_file, "pinned", "")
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
            # alive at +0.55s (~1.00s), so activity stays busy until it exits at ~1.85s.
            self.assertEqual(busy_after_db_reset, ["busy"])
            self.assertEqual(
                seen,
                [
                    ("starting", "idle"),
                    ("running", "idle"),
                    ("running", "busy"),
                    ("running", "idle"),
                ],
            )
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["activity"], "idle")

    def test_supervisor_writes_and_clears_connection_problem_from_stop_events(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            keychain = FileKeychain(tmp / "keychain.json")
            keychain.seed(ACCOUNTS, live="a@x.com")
            store = AccountStore(keychain, tmp / "slot.lock")
            status_file = tmp / "status.json"
            log_file = tmp / "agy.log"
            plan = write_plan(
                tmp,
                [
                    {
                        "events": [
                            {
                                "after": 0.1,
                                "reason": "ERROR",
                                "error": "UNAUTHENTICATED (code 401): invalid credentials",
                                "conversation_id": "conv-401",
                            }
                        ],
                        "exit_after": 0.35,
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
                status=SessionStatus(status_file, "pinned", ""),
                say=lambda _: None,
            )
            with mock.patch.dict("os.environ", {"FAKE_AGY_PLAN": str(plan)}):
                code = supervisor.run([])

            self.assertEqual(code, 0)
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["connection_problem"], "auth")
            self.assertGreater(payload["connection_problem_at"], 0)


if __name__ == "__main__":
    unittest.main()
