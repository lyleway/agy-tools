"""Tracking conversation ids, titles and activity from agy logs and the summaries DB."""

from __future__ import annotations

import contextlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agylib.conversation_meta import (
    ConversationLogTail,
    ConversationMeta,
    SummaryReader,
    app_data_dir_from_transcript,
    latest_conversation_model,
)
from tests.summaries_db import create_summaries_db, upsert_summary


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

    def test_tracks_the_newest_selected_model_label(self) -> None:
        tail = ConversationLogTail(self.log)
        self.assertIsNone(tail.take_selected_model())
        self.log.write_text(
            "I1218 13:16:23.721240 1811 model_config_manager.go:410] "
            'Propagating selected model override to backend: label="Claude Sonnet 5.5 (High)"\n',
            encoding="utf-8",
        )
        tail.poll()
        self.assertEqual(tail.take_selected_model(), "Claude Sonnet 5.5 (High)")
        self.assertIsNone(tail.take_selected_model())
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(
                "I1218 13:20:00.000000 1812 model_config_manager.go:410] "
                "Propagating selected model override to backend: "
                'label="Gemini 4 Neon (High)"\n'
            )
        tail.poll()
        self.assertEqual(tail.take_selected_model(), "Gemini 4 Neon (High)")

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


class LatestConversationModelTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "cli-data"
        self.logs = self.root / "brain" / "conv-1" / ".system_generated" / "logs"
        self.logs.mkdir(parents=True)

    def test_reads_the_newest_model_even_far_behind_a_large_afterward(self) -> None:
        transcript = self.logs / "transcript.jsonl"
        transcript.write_text(
            '{"type":"PLANNER_RESPONSE","model":"gemini-4-neon-high"}\n'
            '{"type":"PLANNER_RESPONSE","model":"claude-sonnet-5-5-high"}\n'
            + '{"type":"GENERIC","content":"'
            + "x" * (600 * 1024)
            + '"}\n',
            encoding="utf-8",
        )
        self.assertEqual(latest_conversation_model(self.root, "conv-1"), "claude-sonnet-5-5-high")

    def test_falls_back_to_the_full_transcript_and_missing_data_is_empty(self) -> None:
        self.assertEqual(latest_conversation_model(self.root, "conv-1"), "")
        (self.logs / "transcript_full.jsonl").write_text(
            '{"type":"PLANNER_RESPONSE","model":"gemini-4-neon-high"}\n', encoding="utf-8"
        )
        self.assertEqual(latest_conversation_model(self.root, "conv-1"), "gemini-4-neon-high")
        self.assertEqual(latest_conversation_model(self.root, "missing"), "")
        self.assertEqual(latest_conversation_model(self.root, "../outside"), "")
        self.assertEqual(latest_conversation_model(None, "conv-1"), "")

    def test_damaged_lines_are_skipped(self) -> None:
        (self.logs / "transcript.jsonl").write_text(
            '{"type":"PLANNER_RESPONSE","model":"gemini-4-neon-high"}\n'
            "{broken\n"
            '{"type":"PLANNER_RESPONSE","model":3}\n',
            encoding="utf-8",
        )
        self.assertEqual(latest_conversation_model(self.root, "conv-1"), "gemini-4-neon-high")


class SummaryReaderTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_reads_title_preview_fallback_and_activity_with_cache(self) -> None:
        db = create_summaries_db(self.root)
        upsert_summary(db, "c1", "", "修复\n  登录态问题", "CASCADE_RUN_STATUS_RUNNING")

        reader = SummaryReader(self.root)
        self.assertEqual(reader.read(""), None)
        self.assertEqual(reader.read("c1"), ConversationMeta("修复 登录态问题", "busy"))

        # Unchanged file stamp skips opening SQLite again.
        with mock.patch("agylib.conversation_meta.sqlite3.connect") as connect:
            self.assertEqual(reader.read("c1"), ConversationMeta("修复 登录态问题", "busy"))
            connect.assert_not_called()

        # Updated DB transitions to formal title and idle state.
        upsert_summary(db, "c1", "修复登录态", "修复\n  登录态问题", "CASCADE_RUN_STATUS_IDLE")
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


if __name__ == "__main__":
    unittest.main()
