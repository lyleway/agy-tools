"""Sessions anchored to an account: confirmed start, pinned quota handling, live groups."""

from __future__ import annotations

import dataclasses
import unittest

from agylib.rotation_groups import RotationGroups
from agylib.selection import Choice
from tests.scenario import RESUME, Scenario, quota_event
from tests.support import ACCOUNTS, TEST_SETTINGS, process_exists

A, B, C = ACCOUNTS


class AnchoredStartTest(unittest.TestCase):
    def test_starts_on_the_chosen_account_and_gives_the_slot_back(self) -> None:
        s = Scenario(self, [{"exit_after": 0.2}], anchor=B)
        before = s.slot_raw()
        code, _ = s.run(["--model", "m"])
        self.assertEqual(code, 0)
        (launch,) = s.launches()
        self.assertEqual(launch["slot"], B)
        self.assertEqual(launch["argv"], ["--model", "m", "--log-file", str(s.log_file)])
        self.assertEqual(s.slot_raw(), before)
        self.assertEqual((s.status()["state"], s.status()["account"]), ("running", B))

    def test_agy_storing_its_refreshed_token_does_not_leave_the_slot_changed(self) -> None:
        s = Scenario(self, [{"exit_after": 0.2, "write_back": True}], anchor=B)
        before = s.slot_raw()
        s.run()
        self.assertEqual(s.slot_raw(), before)

    def test_a_login_as_another_account_cancels_the_start(self) -> None:
        s = Scenario(self, [{"signed_in_as": C}], anchor=B)
        before = s.slot_raw()
        code, err = s.run()
        self.assertEqual(code, 1)
        self.assertIn("不一致", err)
        self.assertEqual(s.slot_raw(), before)
        self.assertEqual(s.status()["state"], "failed")
        self.assertIn("不一致", str(s.status()["message"]))
        self.assertFalse(process_exists(int(str(s.launches()[0]["pid"]))))

    def test_no_login_confirmation_in_time_cancels_the_start(self) -> None:
        settings = dataclasses.replace(TEST_SETTINGS, auth_timeout_seconds=0.5)
        s = Scenario(self, [{"skip_sign_in_log": True}], anchor=B, settings=settings)
        before = s.slot_raw()
        code, err = s.run()
        self.assertEqual(code, 1)
        self.assertIn("超时", err)
        self.assertEqual(s.slot_raw(), before)
        self.assertFalse(process_exists(int(str(s.launches()[0]["pid"]))))

    def test_a_log_left_by_an_earlier_run_does_not_confirm_the_login(self) -> None:
        settings = dataclasses.replace(TEST_SETTINGS, auth_timeout_seconds=0.5)
        s = Scenario(self, [{"skip_sign_in_log": True}], anchor=B, settings=settings)
        s.log_file.write_text(f"OAuth: authenticated successfully as {B}\n", encoding="utf-8")
        before = s.slot_raw()
        code, err = s.run()
        self.assertEqual(code, 1)
        self.assertIn("超时", err)
        self.assertEqual(s.slot_raw(), before)

    def test_agy_quitting_before_it_signs_in_is_reported(self) -> None:
        s = Scenario(self, [{"exit_after": 0.1, "skip_sign_in_log": True}], anchor=B)
        code, err = s.run()
        self.assertEqual(code, 1)
        self.assertIn("立即退出", err)

    def test_an_account_without_a_login_backup_never_starts_agy(self) -> None:
        s = Scenario(self, [{"exit_after": 0.1}], anchor="nobody@x.com")
        before = s.slot_raw()
        code, err = s.run()
        self.assertEqual(code, 1)
        self.assertIn("nobody@x.com", err)
        self.assertEqual((s.launches(), s.slot_raw()), ([], before))
        self.assertEqual(s.status()["state"], "failed")


class SpokenLinesTest(unittest.TestCase):
    """What the supervisor says goes through `say`; the app passes one that prints nothing."""

    def test_a_failed_start_reaches_the_banner_and_not_the_terminal(self) -> None:
        said: list[str] = []
        s = Scenario(self, [{"signed_in_as": C}], anchor=B, say=said.append)
        code, err = s.run()
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(len(said), 1)
        self.assertIn("不一致", said[0])
        self.assertIn("不一致", str(s.status()["message"]))

    def test_the_auto_switch_notice_goes_through_say_too(self) -> None:
        said: list[str] = []
        s = Scenario(
            self,
            [{"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice(C, 80)],
            anchor=B,
            say=said.append,
        )
        self.assertEqual(s.run(), (0, ""))
        self.assertTrue(any("切换到" in line for line in said))

    def test_an_agy_that_cannot_be_started_is_explained_in_plain_words(self) -> None:
        s = Scenario(self, [{"exit_after": 0.1}], anchor=B, agy_wrapper=True, say=lambda _: None)
        s.wrapper.unlink()
        self.assertEqual(s.run(), (1, ""))
        status = s.status()
        self.assertEqual(status["state"], "failed")
        self.assertNotIn("Errno", str(status["message"]))
        self.assertNotIn("WinError", str(status["message"]))
        journal = s.journal()
        self.assertTrue("Errno" in journal or "WinError" in journal, journal)


class PinnedSessionTest(unittest.TestCase):
    def test_an_exhausted_quota_is_reported_and_not_worked_around(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event()], "exit_after": 1.3, "exit_code": 7}],
            [Choice(C, 90)],
            anchor=B,
            pinned=True,
        )
        code, _ = s.run()
        self.assertEqual(code, 7)
        self.assertEqual((s.pick_calls, len(s.launches())), ([], 1))
        status = s.status()
        self.assertEqual((status["state"], status["account"]), ("exhausted", B))
        self.assertIn("固定使用", str(status["message"]))
        self.assertIn("约 33 分钟后恢复", str(status["message"]))
        self.assertEqual(status["conversation_id"], "conv-0001-aaaa")
        self.assertEqual(len(s.alerts), 1)

    def test_a_turn_that_goes_through_clears_the_exhausted_state(self) -> None:
        events = [quota_event(0.1), {"after": 0.4, "reason": "NO_TOOL_CALL"}]
        s = Scenario(self, [{"events": events, "exit_after": 1.4}], anchor=B, pinned=True)
        s.run()
        self.assertEqual(s.status()["state"], "running")

    def test_a_command_a_hook_answered_does_not_clear_the_exhausted_state(self) -> None:
        # Typing `/doctor` ends a "turn" without any model call: nothing has recovered.
        events = [quota_event(0.1), {"after": 0.4, "reason": "TERMINAL_CUSTOM_HOOK"}]
        s = Scenario(self, [{"events": events, "exit_after": 1.4}], anchor=B, pinned=True)
        s.run()
        self.assertEqual(s.status()["state"], "exhausted")

    def test_repeated_errors_inside_the_cooldown_keep_the_state_without_new_alerts(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(0.15), quota_event(0.65)], "exit_after": 1.6}],
            anchor=B,
            pinned=True,
        )
        s.run()
        self.assertEqual((s.status()["state"], len(s.alerts)), ("exhausted", 1))
        self.assertIn("冷却中", s.journal())


class AutoSessionTest(unittest.TestCase):
    def test_rotation_switches_and_reports_the_new_account(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice(C, 80)],
            anchor=B,
        )
        s.run()
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (B, C))
        # Only the first start asks agy for a log; the resumed one is a plain resume.
        self.assertEqual(second["argv"], RESUME)
        self.assertEqual((s.status()["state"], s.status()["account"]), ("running", C))

    def test_the_groups_are_read_again_at_every_switch(self) -> None:
        groups = [RotationGroups({"G": (A, B)}), RotationGroups({"G": (B, C)})]
        s = Scenario(
            self,
            [{"events": [quota_event()]}, {"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice(C, 80), Choice(B, 80)],
            anchor=B,
            groups=lambda: groups[min(len(s.pick_pools), 1)],
            settings=dataclasses.replace(TEST_SETTINGS, fast_fail_seconds=0.0),
        )
        s.run()
        # What the picker is offered: the group of that moment, without the account that ran out.
        self.assertEqual(s.pick_pools, [[A], [B]])

    def test_a_session_only_ever_moves_inside_the_group_of_its_account(self) -> None:
        groups = RotationGroups({"Pro": (A, C), "Free": (B,)})
        s = Scenario(
            self,
            [{"events": [quota_event()]}, {"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice(C, 80), Choice(A, 60)],
            anchor=A,
            groups=lambda: groups,
            settings=dataclasses.replace(TEST_SETTINGS, fast_fail_seconds=0.0),
        )
        s.run()
        # B is never offered, whatever it has left: it is in the other group.
        self.assertEqual(s.pick_pools, [[C], [A]])
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, C, A])

    def test_a_session_alone_in_its_group_stays_where_it_is(self) -> None:
        groups = RotationGroups({"Pro": (A, B), "Free": (C,)})
        s = Scenario(
            self,
            [{"events": [quota_event()], "exit_after": 1.2}],
            [Choice(B, 90)],
            anchor=C,
            groups=lambda: groups,
        )
        before = s.slot_raw()
        s.run()
        self.assertEqual((s.pick_calls, len(s.launches())), ([], 1))
        self.assertEqual((s.status()["state"], s.status()["account"]), ("exhausted", C))
        self.assertIn("分组「Free」里没有其它账号", str(s.status()["message"]))
        self.assertEqual(s.slot_raw(), before)


if __name__ == "__main__":
    unittest.main()
