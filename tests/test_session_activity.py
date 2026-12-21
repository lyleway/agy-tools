"""What a session is doing, from agy's payload and from what the conversation database says."""

from __future__ import annotations

import json
import unittest
from typing import get_args

from agylib import hud
from agylib.session_activity import activity_of
from agylib.session_status import SessionActivity
from tests.support import recorded_status


def _live(name: str = "idle", **changes: object) -> hud.Status:
    status = hud.parse(json.dumps(recorded_status(name, **changes)))
    assert status is not None
    return status


class ActivityOfTest(unittest.TestCase):
    def test_each_real_payload_says_what_the_session_does(self) -> None:
        expected = {
            "starting": "starting",
            "idle": "idle",
            "working": "working",
            "subagents": "working",
            "confirm": "confirm",
            "question": "input",
            "review": "review",
            "subagent_idle": "subagent",
        }
        for name, activity in expected.items():
            self.assertEqual(activity_of("idle", _live(name))[0], activity, name)

    def test_an_error_is_one_too(self) -> None:
        self.assertEqual(activity_of("idle", _live(agent_state="error")), ("error", 0))

    def test_the_subagents_that_run_are_counted(self) -> None:
        self.assertEqual(activity_of("idle", _live("subagent_idle")), ("subagent", 1))
        self.assertEqual(activity_of("busy", _live("subagents")), ("working", 1))
        self.assertEqual(activity_of("idle", _live("idle")), ("idle", 0))

    def test_without_a_payload_the_conversation_database_decides(self) -> None:
        self.assertEqual(activity_of("busy", None), ("working", 0))
        self.assertEqual(activity_of("idle", None), ("idle", 0))

    def test_a_payload_that_does_not_say_what_the_session_does_is_no_account(self) -> None:
        payload = recorded_status("subagent_idle")
        del payload["agent_state"]
        live = hud.parse(json.dumps(payload))
        self.assertEqual(activity_of("busy", live), ("working", 0))
        self.assertEqual(activity_of("idle", live), ("idle", 0))

    def test_a_turn_that_runs_is_not_idle_whatever_the_payload_still_says(self) -> None:
        # The database leads the payload by the moment between a message and agy's state change.
        self.assertEqual(activity_of("busy", _live("idle")), ("working", 0))

    def test_what_the_user_must_see_is_not_hidden_by_a_turn_that_runs(self) -> None:
        for name, activity in (("confirm", "confirm"), ("question", "input"), ("review", "review")):
            self.assertEqual(activity_of("busy", _live(name))[0], activity, name)
        self.assertEqual(activity_of("busy", _live(agent_state="error"))[0], "error")
        self.assertEqual(activity_of("busy", _live("subagent_idle"))[0], "subagent")

    def test_a_payload_that_says_working_is_not_undone_by_an_idle_database(self) -> None:
        self.assertEqual(activity_of("idle", _live("working")), ("working", 0))


class VocabularyTest(unittest.TestCase):
    def test_the_status_file_has_a_word_for_every_activity_of_the_payload(self) -> None:
        # The words are the ones the HUD program uses for its own, and the app shows them.
        self.assertEqual(
            set(get_args(SessionActivity)), {activity.value for activity in hud.Activity}
        )


if __name__ == "__main__":
    unittest.main()
