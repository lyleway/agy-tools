"""Waiting for the earliest 5-hour/weekly reset after every account family ran dry."""

from __future__ import annotations

import dataclasses
import time
import unittest

from agylib.quota import AccountQuota, Bucket
from agylib.selection import Choice, Shortfall
from agylib.supervisor_settings import Settings
from agylib.usage_cache import UsageCache
from tests.scenario import RESUME, Scenario, quota_event, swap_event
from tests.support import ACCOUNTS, TEST_SETTINGS

A, B, C = ACCOUNTS
NO_RESET_QUOTA = quota_event(error="RESOURCE_EXHAUSTED (code 429): Individual quota reached.")


def _wait_settings(backoff: float = 0.2, max_backoff: float = 0.5) -> Settings:
    return dataclasses.replace(
        TEST_SETTINGS,
        exhausted_wait_backoff_seconds=backoff,
        exhausted_wait_backoff_max_seconds=max_backoff,
    )


def _reset_after(seconds: float) -> str:
    from datetime import datetime, timezone

    moment = datetime.fromtimestamp(time.time() + seconds, timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _seed_reset(s: Scenario, email: str, seconds: float) -> None:
    reset = _reset_after(seconds)
    cache = UsageCache.load(s.cache_path)
    cache.record(
        email,
        AccountQuota("ok", {"gw": Bucket(0, reset), "g5": Bucket(0, reset)}),
        time.time(),
    )
    cache.save()


class WaitRecoveryTest(unittest.TestCase):
    def test_waits_for_the_reset_then_retries_including_the_current_account(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(after=0.05)]}, {"exit_after": 0.2}],
            [Shortfall(), Choice(B, 80)],
            anchor=A,
            settings=_wait_settings(),
        )
        _seed_reset(s, B, 0.7)
        code, err = s.run()
        self.assertEqual(code, 0)
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (A, B))
        self.assertEqual(second["argv"], RESUME)
        self.assertEqual(s.pick_calls, [(A, "gemini"), ("", "gemini")])
        self.assertEqual(s.pick_pools, [[B, C], [A, B, C]])
        status = s.status()
        self.assertEqual((status["state"], status["account"]), ("running", B))
        self.assertIn("等待的额度窗口已恢复", err)
        self.assertIn("等待的额度窗口已恢复", s.journal())

    def test_the_status_shows_the_countdown_while_waiting(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(after=0.05)], "exit_after": 0.4}],
            [Shortfall()],
            anchor=A,
            settings=_wait_settings(),
        )
        code, _ = s.run()
        self.assertEqual((code, len(s.launches()), len(s.pick_calls)), (0, 1, 1))
        status = s.status()
        self.assertEqual(status["state"], "exhausted")
        message = str(status["message"])
        self.assertIn("额度均不足", message)
        self.assertIn("约 33 分钟后自动重试", message)
        self.assertIsNone(s.supervisor._switcher.wait_due)

    def test_without_a_reset_time_it_retries_after_backoff(self) -> None:
        s = Scenario(
            self,
            [{"events": [NO_RESET_QUOTA]}, {"exit_after": 0.2}],
            [Shortfall(), Choice(B, 80)],
            anchor=A,
            settings=_wait_settings(backoff=0.2),
        )
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, B])
        self.assertEqual(len(s.pick_calls), 2)

    def test_a_failed_retry_rearms_quietly_and_tries_again(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(after=0.05)]}, {"exit_after": 0.2}],
            [Shortfall(), Shortfall(), Choice(B, 80)],
            anchor=A,
            settings=_wait_settings(backoff=0.2),
        )
        _seed_reset(s, B, 0.7)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, B])
        self.assertEqual(len(s.pick_calls), 3)
        self.assertIn("等待恢复后仍无可用额度", s.journal())
        self.assertEqual(s.status()["state"], "running")

    def test_a_normal_completed_turn_clears_the_wait(self) -> None:
        events = [quota_event(after=0.05), {"after": 0.45, "reason": "NO_TOOL_CALL"}]
        s = Scenario(
            self,
            [{"events": events, "exit_after": 0.8}],
            [Shortfall()],
            anchor=A,
            settings=_wait_settings(),
        )
        _seed_reset(s, B, 1.5)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual((len(s.launches()), len(s.pick_calls)), (1, 1))
        status = s.status()
        self.assertEqual(status["state"], "running")
        self.assertNotIn("自动重试", str(status["message"]))
        self.assertIsNone(s.supervisor._switcher.wait_due)

    def test_a_user_swap_cancels_the_wait(self) -> None:
        events = [quota_event(after=0.05), swap_event(after=0.45)]
        s = Scenario(
            self,
            [{"events": events}, {"exit_after": 0.2}],
            [Shortfall(), Choice(C, 80)],
            anchor=A,
            settings=_wait_settings(),
        )
        _seed_reset(s, B, 1.5)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, C])
        self.assertEqual(len(s.pick_calls), 2)
        self.assertIsNone(s.supervisor._switcher.wait_due)
        self.assertEqual((s.status()["state"], s.status()["account"]), ("running", C))

    def test_when_agy_exits_while_waiting_the_session_is_not_reopened(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(after=0.05)], "exit_after": 0.6}],
            [Shortfall(), Choice(B, 80)],
            anchor=A,
            settings=_wait_settings(),
        )
        _seed_reset(s, B, 1.5)
        code, _ = s.run()
        self.assertEqual((code, len(s.launches()), len(s.pick_calls)), (0, 1, 1))
        self.assertEqual(s.status()["state"], "exhausted")
        self.assertIsNone(s.supervisor._switcher.wait_due)

    def test_a_pinned_session_never_waits_or_retries(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(after=0.05)], "exit_after": 0.3}],
            [Shortfall(), Choice(B, 80)],
            anchor=A,
            pinned=True,
            settings=_wait_settings(),
        )
        _seed_reset(s, B, 0.7)
        s.run()
        self.assertEqual((len(s.launches()), len(s.pick_calls)), (1, 0))
        status = s.status()
        self.assertEqual(status["state"], "exhausted")
        self.assertNotIn("自动重试", str(status["message"]))
        self.assertIsNone(s.supervisor._switcher.wait_due)

    def test_a_session_without_live_status_does_not_retry_on_its_own(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event(after=0.05)], "exit_after": 0.4}],
            [Shortfall(), Choice(B, 80)],
            settings=_wait_settings(),
        )
        _seed_reset(s, B, 0.4)
        code, _ = s.run()
        self.assertEqual((code, len(s.launches()), len(s.pick_calls)), (0, 1, 1))


if __name__ == "__main__":
    unittest.main()
