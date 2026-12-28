"""The exhausted-wait timer: reset countdown, refresh and backoff without a reset time."""

from __future__ import annotations

import unittest

from agylib.exhausted_wait import ExhaustedWait


class ExhaustedWaitTest(unittest.TestCase):
    def test_a_known_deadline_is_waited_for_with_a_countdown(self) -> None:
        wait = ExhaustedWait(60.0, 300.0)
        due = wait.arm(1000.0, "额度均不足", 900.0)
        self.assertEqual(due, 1000.0)
        self.assertEqual(wait.message(900.0), "额度均不足（约 1 分钟后自动重试）")
        self.assertEqual(wait.message(400.0), "额度均不足（约 10 分钟后自动重试）")
        self.assertIsNone(wait.refresh_message(900.0))
        self.assertEqual(wait.refresh_message(400.0), "额度均不足（约 10 分钟后自动重试）")
        wait.clear()
        self.assertFalse(wait.active)
        self.assertIsNone(wait.due)

    def test_without_a_deadline_it_starts_at_the_initial_backoff(self) -> None:
        wait = ExhaustedWait(30.0, 120.0)
        self.assertEqual(wait.arm(None, "额度均不足", 100.0), 130.0)
        self.assertEqual(wait.rearm(None, 200.0), 260.0)
        self.assertEqual(wait.rearm(None, 400.0), 520.0)
        self.assertEqual(wait.rearm(None, 600.0), 720.0)

    def test_a_reset_based_wait_that_fails_falls_back_to_the_initial_backoff(self) -> None:
        wait = ExhaustedWait(30.0, 120.0)
        wait.arm(100.0, "额度均不足", 50.0)
        self.assertEqual(wait.rearm(None, 150.0), 180.0)
        self.assertEqual(wait.rearm(None, 200.0), 260.0)

    def test_a_later_deadline_after_a_failed_retry_waits_for_that_reset(self) -> None:
        wait = ExhaustedWait(30.0, 120.0)
        wait.arm(100.0, "额度均不足", 50.0)
        self.assertEqual(wait.rearm(400.0, 150.0), 400.0)
        self.assertEqual(wait.rearm(None, 450.0), 480.0)


if __name__ == "__main__":
    unittest.main()
