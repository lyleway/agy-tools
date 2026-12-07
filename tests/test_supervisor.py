"""Supervisor decisions: switching, giving up, stop-loss and alarms (scripted fake agy)."""

from __future__ import annotations

import dataclasses
import unittest
from unittest import mock

from agylib.accounts import AccountError
from agylib.selection import Choice, Shortfall, UnjudgedAccountsError
from tests.scenario import CONVERSATION, QUOTA, RESUME, Scenario, quota_event
from tests.support import TEST_SETTINGS, app_login_of, process_exists, sign_in_app


class SwitchTest(unittest.TestCase):
    def test_switches_account_and_resumes_the_same_conversation(self) -> None:
        s = Scenario(
            self, [{"events": [quota_event()]}, {"exit_after": 0.2}], [Choice("b@x.com", 90)]
        )
        with mock.patch("agylib.agy_process.terminal.sane") as sane:
            code, err = s.run()
        self.assertEqual(code, 0)
        # The old agy left on SIGTERM by itself; the kill-and-repair path was not needed.
        sane.assert_not_called()
        first, second = s.launches()
        self.assertFalse(process_exists(int(str(first["pid"]))))
        self.assertEqual((first["argv"], first["slot"]), ([], "a@x.com"))
        self.assertEqual((second["argv"], second["slot"]), (RESUME, "b@x.com"))
        self.assertEqual(s.pick_calls, [("a@x.com", "gemini")])
        self.assertEqual(s.slot_email(), "b@x.com")
        for text in ("a 额度已用尽", "约 33 分钟后恢复", "切换到 b", "剩余 90%", CONVERSATION[:8]):
            self.assertIn(text, err)
            self.assertIn(text, s.journal())
        self.assertEqual(s.alerts, [])

    def test_an_automatic_switch_leaves_the_antigravity_app_alone(self) -> None:
        s = Scenario(
            self, [{"events": [quota_event()]}, {"exit_after": 0.2}], [Choice("b@x.com", 90)]
        )
        app_login = sign_in_app(s.keychain, "a@x.com")
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual(s.slot_email(), "b@x.com")
        self.assertEqual(app_login_of(s.keychain), app_login)

    def test_a_switch_that_rests_on_an_unconfirmed_report_says_so(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice("b@x.com", 90, confirmed=False)],
        )
        _, err = s.run()
        for text in ("切换到 b", "上次查到剩余 90%，这次没能确认"):
            self.assertIn(text, err)
            self.assertIn(text, s.journal())
        self.assertNotIn("（剩余", err)

    def test_resume_keeps_user_options_and_drops_session_flags(self) -> None:
        s = Scenario(
            self, [{"events": [quota_event()]}, {"exit_after": 0.2}], [Choice("b@x.com", 50)]
        )
        s.run(["--model", "m", "-c", "--effort", "high"])
        first, second = s.launches()
        self.assertEqual(first["argv"], ["--model", "m", "-c", "--effort", "high"])
        self.assertEqual(second["argv"], ["--model", "m", "--effort", "high", *RESUME])

    def test_agy_exit_status_is_passed_through(self) -> None:
        s = Scenario(self, [{"exit_after": 0.2, "exit_code": 3}])
        self.assertEqual(s.run()[0], 3)
        self.assertEqual(s.pick_calls, [])

    def test_other_stop_events_are_ignored(self) -> None:
        events = [
            {"after": 0.1, "reason": "NO_TOOL_CALL"},
            {"after": 0.2, "reason": "USER_CANCELED", "error": QUOTA},
            {"after": 0.3, "reason": "ERROR", "error": "context deadline exceeded"},
        ]
        s = Scenario(self, [{"events": events, "exit_after": 0.6}])
        self.assertEqual(s.run()[0], 0)
        self.assertEqual((s.pick_calls, s.alerts, len(s.launches())), ([], [], 1))


class GiveUpTest(unittest.TestCase):
    def test_no_account_with_quota_keeps_the_session_and_restores_the_slot(self) -> None:
        s = Scenario(self, [{"events": [quota_event()], "exit_after": 1.3, "exit_code": 7}])
        before = s.slot_raw()
        code, err = s.run()
        self.assertEqual(code, 7)
        self.assertEqual(len(s.launches()), 1)
        self.assertEqual(s.slot_raw(), before)
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("额度均不足", s.alerts[0])
        self.assertIn("额度均不足", err)

    def test_the_journal_keeps_what_each_candidate_showed_but_the_notice_stays_short(self) -> None:
        shown = "b@x.com: Gemini 每周 0%, Gemini 5小时 100%"
        s = Scenario(self, [{"events": [quota_event()], "exit_after": 1.2}], [Shortfall(shown)])
        self.assertEqual(s.run()[0], 0)
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("额度均不足", s.alerts[0])
        self.assertNotIn(shown, s.alerts[0])
        self.assertIn(f"a: 分组「G」里其余账号额度均不足，保持当前会话（{shown}）", s.journal())

    def test_picker_failure_gives_up_and_restores_the_slot(self) -> None:
        s = Scenario(
            self, [{"events": [quota_event()], "exit_after": 1.2}], [AccountError("钥匙串不可用")]
        )
        before = s.slot_raw()
        self.assertEqual(s.run()[0], 0)
        self.assertEqual(s.slot_raw(), before)
        self.assertIn("切换失败: 钥匙串不可用", s.alerts[0])

    def test_candidates_that_could_not_be_judged_are_not_called_short_of_quota(self) -> None:
        unjudged = UnjudgedAccountsError("没能确认其余账号的额度，请检查网络后再试", "b: timeout")
        s = Scenario(self, [{"events": [quota_event()], "exit_after": 1.2}], [unjudged])
        before = s.slot_raw()
        self.assertEqual(s.run()[0], 0)
        self.assertEqual(s.slot_raw(), before)
        self.assertIn("没能确认其余账号的额度", s.alerts[0])
        self.assertNotIn("额度均不足", s.alerts[0])
        self.assertIn("b: timeout", s.journal())

    def test_event_without_conversation_id_cannot_be_resumed(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(conversation_id="")], "exit_after": 1.2}],
            [Choice("b@x.com", 90)],
        )
        s.run()
        self.assertEqual((s.pick_calls, len(s.launches())), ([], 1))
        self.assertIn("无法自动接着继续", s.alerts[0])

    def test_after_giving_up_further_errors_are_not_re_examined(self) -> None:
        s = Scenario(self, [{"events": [quota_event(0.15), quota_event(0.6)], "exit_after": 1.5}])
        s.run()
        self.assertEqual(len(s.pick_calls), 1)
        self.assertIn("冷却中", s.journal())
        self.assertEqual(len(s.alerts), 1)

    def test_picking_again_is_allowed_once_the_cooldown_has_passed(self) -> None:
        settings = dataclasses.replace(TEST_SETTINGS, give_up_cooldown_seconds=0.3)
        s = Scenario(
            self,
            [{"events": [quota_event(0.15), quota_event(0.9)], "exit_after": 1.8}],
            settings=settings,
        )
        s.run()
        self.assertEqual(len(s.pick_calls), 2)


class StopLossTest(unittest.TestCase):
    def test_gives_up_once_every_other_account_failed_right_after_switching(self) -> None:
        launches: list[dict[str, object]] = [
            {"events": [quota_event()]},
            {"events": [quota_event()]},
            {"events": [quota_event()], "exit_after": 0.8, "exit_code": 5},
        ]
        s = Scenario(self, launches, [Choice("b@x.com", 90), Choice("c@x.com", 90)])
        code, _ = s.run()
        self.assertEqual((code, len(s.launches()), len(s.pick_calls)), (5, 3, 2))
        self.assertEqual(
            [launch["slot"] for launch in s.launches()], ["a@x.com", "b@x.com", "c@x.com"]
        )
        self.assertIn("立即再次耗尽", s.alerts[0])

    def test_failures_long_after_a_switch_do_not_count(self) -> None:
        settings = dataclasses.replace(TEST_SETTINGS, fast_fail_seconds=0.3)
        launches: list[dict[str, object]] = [
            {"events": [quota_event(0.1)]},
            {"events": [quota_event(1.0)]},
            {"events": [quota_event(1.0)]},
            {"exit_after": 0.2},
        ]
        picks = [Choice("b@x.com", 90), Choice("c@x.com", 90), Choice("b@x.com", 90)]
        s = Scenario(self, launches, picks, settings=settings)
        self.assertEqual(s.run()[0], 0)
        self.assertEqual((len(s.launches()), len(s.pick_calls), s.alerts), (4, 3, []))


class AlarmTest(unittest.TestCase):
    def test_unrecognised_quota_error_alerts_once_and_never_switches(self) -> None:
        error = "RESOURCE_EXHAUSTED (code 429): Rate limit exceeded"
        events = [
            {"after": 0.1, "reason": "ERROR", "error": error},
            {"after": 0.3, "reason": "ERROR", "error": error},
        ]
        s = Scenario(self, [{"events": events, "exit_after": 0.7}], [Choice("b@x.com", 90)])
        self.assertEqual(s.run()[0], 0)
        self.assertEqual((s.pick_calls, len(s.launches())), ([], 1))
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("没能确认", s.alerts[0])
        # What agy actually said is for the journal, not for the notification.
        self.assertNotIn("Rate limit", s.alerts[0])
        self.assertIn("Rate limit exceeded", s.journal())


if __name__ == "__main__":
    unittest.main()
