"""Moving a session because its user asked (`/swap` typed in it), not for want of quota."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from agylib.catalog import Model, ModelCatalog
from agylib.events import StopEvent, SwapRequest
from agylib.selection import Choice, Shortfall
from tests.scenario import (
    CONVERSATION,
    QUOTA,
    REOPEN,
    RESUME,
    Scenario,
    quota_event,
    swap_event,
)
from tests.support import ACCOUNTS

A, B, C = ACCOUNTS
NEON = Model("gemini-4-neon-high", "Gemini 4 Neon (High)")
FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")


class SwapRequestTest(unittest.TestCase):
    def test_the_account_asked_for_takes_the_session_and_reopens_its_conversation(self) -> None:
        s = Scenario(self, [{"events": [swap_event(B)]}, {"exit_after": 0.2}])
        code, err = s.run()
        self.assertEqual(code, 0)
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (A, B))
        # Nothing ran out, so no first message is sent: the conversation just waits for the next.
        self.assertEqual((first["argv"], second["argv"]), ([], REOPEN))
        self.assertEqual(s.pick_calls, [])
        self.assertEqual(s.slot_email(), B)
        for text in ("按你的要求从 a 换到 b", CONVERSATION[:8]):
            self.assertIn(text, err)
            self.assertIn(text, s.journal())
        self.assertEqual(s.alerts, [])

    def test_without_a_named_account_the_picker_chooses(self) -> None:
        s = Scenario(self, [{"events": [swap_event()]}, {"exit_after": 0.2}], [Choice(C, 80)])
        s.run()
        self.assertEqual(s.pick_calls, [(A, "gemini")])
        self.assertEqual(s.pick_pools, [[B, C]])
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, C])

    def test_each_agy_is_told_which_account_it_runs_on(self) -> None:
        s = Scenario(self, [{"events": [swap_event(B)]}, {"exit_after": 0.2}])
        s.run()
        self.assertEqual([launch["account_env"] for launch in s.launches()], [A, B])

    def test_the_move_keeps_the_options_of_the_session(self) -> None:
        s = Scenario(self, [{"events": [swap_event(B)]}, {"exit_after": 0.2}])
        s.run(["--effort", "high", "-c"])
        first, second = s.launches()
        self.assertEqual(first["argv"], ["--effort", "high", "-c"])
        self.assertEqual(second["argv"], ["--effort", "high", *REOPEN])

    def test_nobody_to_move_to_keeps_the_session_and_tells_the_user(self) -> None:
        s = Scenario(
            self, [{"events": [swap_event()], "exit_after": 1.0, "exit_code": 7}], [Shortfall()]
        )
        before = s.slot_raw()
        code, _ = s.run()
        self.assertEqual((code, len(s.launches())), (7, 1))
        self.assertEqual(s.slot_raw(), before)
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("额度均不足", s.alerts[0])
        self.assertIn("额度均不足", s.journal())
        self.assertEqual(s.pick_pools, [[B, C]])

    def test_the_account_it_is_already_on_changes_nothing(self) -> None:
        s = Scenario(self, [{"events": [swap_event(A)], "exit_after": 0.8}])
        self.assertEqual(s.run()[0], 0)
        self.assertEqual((len(s.launches()), s.alerts, s.pick_calls), (1, [], []))

    def test_an_account_that_cannot_be_signed_in_leaves_the_session_running(self) -> None:
        s = Scenario(self, [{"events": [swap_event("nobody@x.com")], "exit_after": 1.0}])
        before = s.slot_raw()
        self.assertEqual(s.run()[0], 0)
        self.assertEqual(len(s.launches()), 1)  # agy was never stopped
        self.assertEqual(s.slot_raw(), before)
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("换号失败", s.alerts[0])

    def test_a_request_without_a_conversation_is_refused(self) -> None:
        s = Scenario(self, [{"events": [swap_event(B, conversation_id="")], "exit_after": 0.8}])
        s.run()
        self.assertEqual(len(s.launches()), 1)
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("无法换号", s.alerts[0])

    def test_a_pinned_session_is_still_moved_by_its_user(self) -> None:
        s = Scenario(
            self, [{"events": [swap_event(C)]}, {"exit_after": 0.2}], anchor=B, pinned=True
        )
        s.run()
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (B, C))
        self.assertEqual((s.status()["state"], s.status()["account"]), ("running", C))

    def test_a_failed_move_leaves_the_state_as_it_was(self) -> None:
        events = [quota_event(0.1), swap_event("nobody@x.com", after=0.6)]
        s = Scenario(self, [{"events": events, "exit_after": 1.4}], anchor=B, pinned=True)
        s.run()
        status = s.status()
        self.assertEqual((status["state"], status["account"]), ("exhausted", B))
        self.assertIn("固定使用", str(status["message"]))

    def test_a_failed_swap_puts_the_reason_on_the_running_sessions_status(self) -> None:
        s = Scenario(
            self,
            [{"events": [swap_event()], "exit_after": 0.8}],
            [Shortfall()],
            anchor=A,
        )
        s.run()
        status = s.status()
        self.assertEqual((status["state"], status["account"]), ("running", A))
        self.assertIn("额度均不足", str(status["message"]))
        self.assertIn("额度均不足", s.journal())

    def test_the_next_normal_turn_clears_the_failed_swap_notice(self) -> None:
        events = [swap_event(after=0.1), {"after": 0.4, "reason": "COMPLETED"}]
        s = Scenario(self, [{"events": events, "exit_after": 0.8}], [Shortfall()], anchor=A)
        s.run()
        status = s.status()
        self.assertEqual(status["state"], "running")
        self.assertEqual(status["message"], "")

    def test_the_session_moves_again_after_a_swap(self) -> None:
        steps: list[dict[str, object]] = [
            {"events": [swap_event(B)]},
            {"events": [quota_event()]},
            {"exit_after": 0.2},
        ]
        s = Scenario(self, steps, [Choice(C, 80)])
        s.run()
        first, second, third = s.launches()
        self.assertEqual((first["slot"], second["slot"], third["slot"]), (A, B, C))
        self.assertEqual((second["argv"], third["argv"]), (REOPEN, RESUME))
        self.assertEqual(s.pick_calls, [(B, "gemini")])  # the quota switch starts from b

    def test_an_account_without_the_sessions_model_is_refused(self) -> None:
        catalog = ModelCatalog()
        catalog.record(A, [NEON, FLASH], 0.0)
        catalog.record(B, [FLASH], 0.0)
        s = Scenario(
            self,
            [{"events": [swap_event(B, model_name=NEON.id)], "exit_after": 0.8}],
            catalog=lambda: catalog,
        )
        s.run()
        self.assertEqual(len(s.launches()), 1)
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("用不了当前会话的模型", s.alerts[0])


class RequestFileTest(unittest.TestCase):
    """A swap the desktop window asks for beside the session's status file."""

    def _scenario(self, test: unittest.TestCase, launches: list[dict[str, object]]) -> Scenario:
        s = Scenario(test, launches, anchor=A)
        s.supervisor._tracker.set_conversation(CONVERSATION)
        if s.supervisor._status is not None:
            s.supervisor._status.update_conversation(conversation_id=CONVERSATION)
        return s

    def test_the_request_moves_the_session_in_place_and_is_taken_away(self) -> None:
        s = self._scenario(self, [{"exit_after": 1.0}, {"exit_after": 0.2}])
        request_file = s.status_file.with_suffix(".swap")
        request_file.write_text(json.dumps({"target": B}), encoding="utf-8")
        code, _ = s.run()
        self.assertEqual(code, 0)
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (A, B))
        self.assertEqual(second["argv"], REOPEN)
        self.assertEqual((s.status()["state"], s.status()["account"]), ("running", B))
        self.assertFalse(request_file.exists())

    def test_an_empty_target_is_dropped_and_the_session_stays(self) -> None:
        s = self._scenario(self, [{"exit_after": 0.3}])
        request_file = s.status_file.with_suffix(".swap")
        request_file.write_text(json.dumps({"target": ""}), encoding="utf-8")
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual(len(s.launches()), 1)
        self.assertFalse(request_file.exists())
        self.assertEqual(s.status()["account"], A)

    def test_a_request_before_the_conversation_is_known_is_dropped(self) -> None:
        s = Scenario(self, [{"exit_after": 0.3}], anchor=A)
        request_file = s.status_file.with_suffix(".swap")
        request_file.write_text(json.dumps({"target": B}), encoding="utf-8")
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual(len(s.launches()), 1)
        self.assertFalse(request_file.exists())


class DrainTest(unittest.TestCase):
    """What the supervisor does with the requests it finds while it watches."""

    def setUp(self) -> None:
        self.request = SwapRequest(CONVERSATION, "gemini-3.8-flash-high", B)
        self.s = Scenario(self, [{"exit_after": 0.2}])
        self.s.supervisor._tracker = mock.Mock()
        self.launch = mock.Mock()

    def test_a_request_that_finds_agy_gone_is_dropped(self) -> None:
        self.launch.child.poll.return_value = 0
        self.launch.tail.poll.return_value = [self.request]
        self.assertIsNone(self.s.supervisor._drain_updates(self.launch))
        self.launch.tail.requeue.assert_not_called()

    def test_what_arrives_behind_a_request_waits_for_its_turn(self) -> None:
        later = StopEvent(CONVERSATION, "gemini-3.8-flash-high", "ERROR", QUOTA)
        self.launch.child.poll.return_value = None
        self.launch.tail.poll.return_value = [self.request, later]
        self.assertEqual(self.s.supervisor._drain_updates(self.launch), self.request)
        self.launch.tail.requeue.assert_called_once_with([later])


if __name__ == "__main__":
    unittest.main()
