"""A supervised session's status follows its conversation: DB activity, live turns, errors."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agylib.accounts import AccountStore
from agylib.catalog import Model, ModelCatalog
from agylib.conversation_meta import (
    ConversationMeta,
    SummaryReader,
)
from agylib.journal import Journal
from agylib.launch import Anchor
from agylib.selection import Shortfall
from agylib.session_status import SessionStatus
from agylib.supervisor import Supervisor
from tests.summaries_db import create_summaries_db, upsert_summary
from tests.support import ACCOUNTS, FAKE_AGY, ONE_GROUP, TEST_SETTINGS, FileKeychain, write_plan


class SupervisorMetaSyncTest(unittest.TestCase):
    def test_supervisor_ignores_stale_running_status_without_live_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            app_data = tmp / "cli-data"
            db = create_summaries_db(app_data)
            conv_id = "11111111-2222-3333-4444-555555555555"
            upsert_summary(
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
            db = create_summaries_db(app_data)
            conv_id = "11111111-2222-3333-4444-555555555555"
            upsert_summary(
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
            self.assertIn(("running", "working"), seen)
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["activity"], "idle")

    def test_summary_reader_handles_busy_enum_and_transient_sqlite_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db = create_summaries_db(root)
            upsert_summary(db, "c-busy", "执行任务", "执行任务", "CASCADE_RUN_STATUS_BUSY")
            reader = SummaryReader(root)
            meta = reader.read("c-busy")
            self.assertEqual(meta, ConversationMeta("执行任务", "busy"))

            upsert_summary(db, "c-busy", "执行任务2", "执行任务2", "CASCADE_RUN_STATUS_IDLE")
            with mock.patch(
                "agylib.conversation_meta.sqlite3.connect",
                side_effect=sqlite3.OperationalError("locked"),
            ):
                self.assertEqual(reader.read("c-busy"), meta)

            self.assertEqual(reader.read("c-busy"), ConversationMeta("执行任务2", "idle"))

    def test_supervisor_writes_the_model_reported_by_log_and_stop_events(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            keychain = FileKeychain(tmp / "keychain.json")
            keychain.seed(ACCOUNTS, live="a@x.com")
            store = AccountStore(keychain, tmp / "slot.lock")
            status_file = tmp / "status.json"
            log_file = tmp / "agy.log"
            catalog = ModelCatalog()
            catalog.record(
                "a@x.com",
                [Model("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)")],
                1.0,
            )
            models: list[str] = []

            class RecordingStatus(SessionStatus):
                def _write(self) -> None:
                    super()._write()
                    models.append(self.model)

            plan = write_plan(
                tmp,
                [
                    {
                        "log_lines": [
                            {
                                "after": 0.05,
                                "line": (
                                    "I1218 13:16:23.721240 1811 model_config_manager.go:410] "
                                    "Propagating selected model override to backend: "
                                    'label="Claude Sonnet 5.5 (High)"'
                                ),
                            }
                        ],
                        "events": [
                            {
                                "after": 0.2,
                                "reason": "NO_TOOL_CALL",
                                "conversation_id": "conv-model",
                                "model_name": "gemini-4-neon-high",
                            }
                        ],
                        "exit_after": 0.45,
                    }
                ],
            )
            supervisor = Supervisor(
                agy_bin=FAKE_AGY,
                store=store,
                groups=lambda: ONE_GROUP,
                pick=lambda *_: Shortfall(),
                catalog=lambda: catalog,
                journal=Journal(tmp / "journal.log"),
                events_dir=tmp / "events",
                settings=TEST_SETTINGS,
                anchor=Anchor("a@x.com", log_file),
                pinned=True,
                status=RecordingStatus(status_file, "pinned", ""),
                say=lambda _: None,
            )
            with mock.patch.dict("os.environ", {"FAKE_AGY_PLAN": str(plan)}):
                code = supervisor.run([])

            self.assertEqual(code, 0)
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["model"], "gemini-4-neon-high")
            self.assertIn("claude-sonnet-5-5-high", models)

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
