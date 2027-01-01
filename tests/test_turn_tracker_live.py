"""The activity and the context a session's status file shows, from agy's status payload."""

from __future__ import annotations

import json
import unittest

from agylib import hud
from agylib.session_status import ContextUsage, SessionStatus
from agylib.turn_tracker import TurnTracker
from tests.support import recorded_status
from tests.tmpdir import TempDirTestCase

CONVERSATION = "11111111-2222-3333-4444-555555555555"


def _live(name: str = "idle", **changes: object) -> hud.Status:
    status = hud.parse(json.dumps(recorded_status(name, **changes)))
    assert status is not None
    return status


class _LiveTestCase(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.status = SessionStatus(self.tmp / "status.json", "auto", "m")
        self.status.set("running")
        self.tracker = TurnTracker(log_file=None, app_data_dir=None)
        self.tracker.set_conversation(CONVERSATION)

    def written(self) -> dict[str, object]:
        file: dict[str, object] = json.loads((self.tmp / "status.json").read_text("utf-8"))
        return file

    def sync(self, *, write: bool = True) -> tuple[str, int]:
        self.tracker.sync(self.status, write=write, poll_log=False)
        return self.status.activity, self.status.subagents


class LiveActivityTest(_LiveTestCase):
    def test_what_agy_says_it_does_is_what_the_status_file_says(self) -> None:
        cases = {
            "starting": ("starting", 0),
            "idle": ("idle", 0),
            "working": ("working", 0),
            "confirm": ("confirm", 0),
            "question": ("input", 0),
            "review": ("review", 0),
            "subagent_idle": ("subagent", 1),
        }
        for name, expected in cases.items():
            self.tracker.observe_live(_live(name))
            self.assertEqual(self.sync(), expected, name)
            self.assertEqual((self.written()["activity"], self.written()["subagents"]), expected)

    def test_without_a_payload_the_tracker_alone_decides(self) -> None:
        self.assertEqual(self.sync(), ("idle", 0))
        self.tracker.reset_for_switch(CONVERSATION)  # a turn is running on the new agy
        self.assertEqual(self.sync(), ("working", 0))

    def test_idle_is_true_only_when_nothing_is_running_or_waiting(self) -> None:
        self.assertTrue(self.tracker.idle())
        for name in ("starting", "working", "confirm", "question", "review", "subagent_idle"):
            self.tracker.observe_live(_live(name))
            self.assertFalse(self.tracker.idle(), name)
        self.tracker.observe_live(_live("idle"))
        self.assertTrue(self.tracker.idle())
        self.tracker.reset_for_switch(CONVERSATION)
        self.assertFalse(self.tracker.idle())
        self.tracker.observe_live(_live("idle"))
        self.assertFalse(self.tracker.idle())  # a busy turn beats an idle payload

    def test_a_turn_that_runs_beats_an_idle_payload_but_not_a_question(self) -> None:
        self.tracker.reset_for_switch(CONVERSATION)
        self.tracker.observe_live(_live("idle"))
        self.assertEqual(self.sync(), ("working", 0))
        self.tracker.observe_live(_live("confirm"))
        self.assertEqual(self.sync(), ("confirm", 0))

    def test_a_session_that_is_not_running_is_idle_whatever_the_payload_says(self) -> None:
        self.tracker.observe_live(_live("confirm"))
        self.assertEqual(self.sync()[0], "confirm")
        for state in ("switching", "exhausted", "failed"):
            self.status.set(state)
            self.assertEqual(self.sync(), ("idle", 0), state)

    def test_a_switch_forgets_what_the_agy_before_it_said(self) -> None:
        self.tracker.observe_live(_live("confirm"))
        self.assertEqual(self.sync()[0], "confirm")
        self.tracker.reset_for_switch(CONVERSATION)
        self.assertEqual(self.sync()[0], "working")  # the new agy has said nothing yet

    def test_the_file_is_written_when_the_activity_or_the_subagents_change(self) -> None:
        self.tracker.observe_live(_live("idle"))
        self.sync()
        stamp = (self.tmp / "status.json").stat().st_mtime_ns
        self.tracker.observe_live(_live("idle"))
        self.sync()
        self.assertEqual((self.tmp / "status.json").stat().st_mtime_ns, stamp)  # nothing new
        self.tracker.observe_live(_live("subagent_idle"))
        self.sync()
        self.assertEqual(self.written()["subagents"], 1)
        self.tracker.observe_live(_live("subagent_idle", subagents=[{"status": "running"}] * 2))
        self.sync()
        self.assertEqual((self.written()["activity"], self.written()["subagents"]), ("subagent", 2))

    def test_the_state_the_file_leaves_has_no_subagents(self) -> None:
        self.tracker.observe_live(_live("subagent_idle"))
        self.sync()
        self.status.set("switching")
        self.assertEqual((self.written()["activity"], self.written()["subagents"]), ("idle", 0))

    def test_a_sync_that_does_not_write_still_takes_it_over(self) -> None:
        self.tracker.observe_live(_live("review"))
        self.assertEqual(self.sync(write=False), ("review", 0))
        self.assertEqual(self.status.context, ContextUsage(11_236, 512_000, 1_048_576))
        self.assertEqual(self.written()["activity"], "idle")  # the file is not touched
        self.assertNotIn("context", self.written())


class LiveContextTest(_LiveTestCase):
    """What the status file says of the context: prompt tokens and the compaction length."""

    def test_the_context_agy_reports_is_what_the_status_file_says(self) -> None:
        self.tracker.observe_live(_live("idle"))
        self.sync()
        self.assertEqual(
            self.written()["context"], {"used": 9_980, "compacts_at": 512_000, "window": 1_048_576}
        )

    def test_the_file_follows_the_context_as_it_grows(self) -> None:
        self.tracker.observe_live(_live("idle"))
        self.sync()
        stamp = (self.tmp / "status.json").stat().st_mtime_ns
        self.tracker.observe_live(_live("idle"))
        self.sync()
        self.assertEqual((self.tmp / "status.json").stat().st_mtime_ns, stamp)  # nothing new
        self.tracker.observe_live(_live("review"))  # the same activity, more tokens
        self.sync()
        self.assertEqual(
            self.written()["context"], {"used": 11_236, "compacts_at": 512_000, "window": 1_048_576}
        )

    def test_the_model_reported_prompt_is_passed_on_not_the_local_estimate(self) -> None:
        self.tracker.observe_live(
            _live(
                "idle",
                context_window={
                    "total_input_tokens": 574_694,
                    "context_window_size": 1_048_576,
                    "used_percentage": 112.244921875,
                    "current_usage": {
                        "input_tokens": 2_279,
                        "output_tokens": 2_797,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 489_247,
                    },
                },
            )
        )
        self.sync()
        self.assertEqual(
            self.written()["context"],
            {"used": 491_526, "compacts_at": 512_000, "window": 1_048_576},
        )

    def test_without_the_length_agy_compacts_at_there_is_no_context(self) -> None:
        for name in ("starting", "working"):  # no token yet: nothing to tell the length by
            self.tracker.observe_live(_live(name))
            self.sync()
            self.assertNotIn("context", self.written(), name)
        self.tracker.observe_live(_live("idle", context_window={"total_input_tokens": 9}))
        self.sync()
        self.assertNotIn("context", self.written())  # nor a share

    def test_a_snapshot_without_model_reported_tokens_never_reads_as_over(self) -> None:
        self.tracker.observe_live(
            _live(
                "working",
                context_window={
                    "total_input_tokens": 542_643,
                    "context_window_size": 1_048_576,
                    "used_percentage": 105.9849609375,
                    "current_usage": {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 0,
                    },
                },
            )
        )
        self.sync()
        self.assertNotIn("context", self.written())

    def test_an_empty_snapshot_keeps_the_last_model_reported_context(self) -> None:
        self.tracker.observe_live(_live("idle"))
        self.sync()
        self.tracker.observe_live(
            _live(
                "working",
                context_window={
                    "total_input_tokens": 542_643,
                    "context_window_size": 1_048_576,
                    "used_percentage": 105.9849609375,
                    "current_usage": {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 0,
                    },
                },
            )
        )
        self.sync()
        self.assertEqual(
            self.written()["context"],
            {"used": 9_980, "compacts_at": 512_000, "window": 1_048_576},
        )

    def test_a_session_that_is_not_running_has_no_context(self) -> None:
        self.tracker.observe_live(_live("idle"))
        self.sync()
        self.assertIn("context", self.written())
        for state in ("switching", "exhausted", "failed"):
            self.status.set("running")
            self.sync()
            self.assertIn("context", self.written(), state)
            self.status.set(state)
            self.assertNotIn("context", self.written(), state)
            self.sync()
            self.assertNotIn("context", self.written(), state)

    def test_a_switch_forgets_the_context_of_the_agy_before_it(self) -> None:
        self.tracker.observe_live(_live("idle"))
        self.sync()
        self.tracker.reset_for_switch(CONVERSATION)
        self.sync()
        self.assertNotIn("context", self.written())


class ModelSyncTest(_LiveTestCase):
    def test_a_cross_family_move_updates_the_model_id_and_the_synced_status(self) -> None:
        tracker = TurnTracker(
            log_file=None,
            app_data_dir=None,
            model_id_for_label=lambda label: {
                "Gemini Neon": "gemini-4-neon-high",
                "Claude Sonnet": "claude-sonnet-5-5-high",
            }.get(label),
        )
        tracker.set_conversation(CONVERSATION)
        tracker.observe_model_label("Gemini Neon")
        self.assertEqual(tracker.model_id, "gemini-4-neon-high")
        tracker.set_model("claude-sonnet-5-5-high")
        self.assertEqual(tracker.model_id, "claude-sonnet-5-5-high")
        tracker.observe_model_label("Claude Sonnet")
        self.assertEqual(tracker.model_id, "claude-sonnet-5-5-high")
        tracker.sync(self.status, write=True, poll_log=False)
        self.assertEqual(self.written()["model"], "claude-sonnet-5-5-high")


class LiveNoticeTest(_LiveTestCase):
    def test_a_running_sessions_message_is_not_cleared_by_tracker_sync(self) -> None:
        self.status.set("running", "分组「Pro」里的其它账号额度均不足，保持当前会话")
        self.sync()
        self.assertIn("额度均不足", str(self.written()["message"]))
        self.tracker.observe_live(_live("working"))
        self.sync()
        self.assertIn("额度均不足", str(self.written()["message"]))


if __name__ == "__main__":
    unittest.main()
