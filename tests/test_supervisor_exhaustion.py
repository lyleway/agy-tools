"""A supervised session meets a quota error: the quota cache learns of it before the session's
state changes, and a limit that switching accounts cannot help is told, never worked around."""

from __future__ import annotations

import sys
import time
import unittest
from unittest import mock

from agylib import quota
from agylib.quota import AccountQuota, Bucket, reset_epoch
from agylib.selection import Choice
from agylib.session_status import SessionStatus
from agylib.usage_cache import UsageCache, advance
from tests.scenario import RESUME, Scenario, quota_event, status_payload, third_party_event
from tests.support import FIXTURES

A, B, C = "a@x.com", "b@x.com", "c@x.com"
THIRD_PARTY_SECONDS = 4 * 3600 + 59 * 60 + 45
_USAGE = quota.parse_usage((FIXTURES / "usage_real.json").read_text(encoding="utf-8"))
assert _USAGE is not None
KNOWN = AccountQuota("ok", _USAGE.buckets(), _USAGE.members)


def _know(s: Scenario, email: str) -> None:
    """The cache has a probe of `email`, as it does for any account the app has looked at."""
    UsageCache({email: advance(None, KNOWN, 1.0)}, s.cache_path).save()


def _cached(s: Scenario, email: str, key: str) -> Bucket:
    entry = UsageCache.load(s.cache_path).get(email)
    assert entry is not None
    return entry.latest.quota.buckets[key]


class ThirdPartyLimitTest(unittest.TestCase):
    def _assert_ran_out_for(self, s: Scenario, email: str, key: str, seconds: int) -> None:
        """The window `key` of `email` is empty until `seconds` after the session started."""
        bucket = _cached(s, email, key)
        ends = reset_epoch(bucket.reset)
        assert ends is not None
        self.assertEqual(bucket.pct, 0)
        self.assertAlmostEqual(ends, self.started + seconds, delta=30)

    def _run(self, s: Scenario) -> int:
        self.started = time.time()
        return s.run()[0]

    def _assert_told_and_left_where_it_is(self, pinned: bool) -> None:
        s = Scenario(
            self,
            [{"events": [third_party_event()], "exit_after": 1.0}],
            [Choice(C, 90)],
            anchor=B,
            pinned=pinned,
            ledger=True,
        )
        _know(s, B)
        self.assertEqual(self._run(s), 0)
        self.assertEqual((s.pick_calls, len(s.launches())), ([], 1))
        status = s.status()
        self.assertEqual((status["state"], status["account"]), ("exhausted", B))
        for text in ("Claude / GPT 额度已用尽", "约 4 小时 59 分钟后恢复", "/model"):
            self.assertIn(text, str(status["message"]))
        self.assertEqual(len(s.alerts), 1)
        self.assertIn("b: Claude / GPT 额度已用尽", s.alerts[0])
        self._assert_ran_out_for(s, B, "c5", THIRD_PARTY_SECONDS)
        self.assertEqual(_cached(s, B, "g5"), KNOWN.buckets["g5"])

    def test_a_pinned_session_is_told_and_stays_where_it_is(self) -> None:
        self._assert_told_and_left_where_it_is(pinned=True)

    def test_a_session_that_may_rotate_is_told_and_stays_where_it_is_too(self) -> None:
        self._assert_told_and_left_where_it_is(pinned=False)

    def test_a_session_without_a_status_file_is_left_alone_too(self) -> None:
        steps = [{"events": [third_party_event()], "exit_after": 1.0}]
        s = Scenario(self, steps, [Choice(B, 90)], ledger=True)
        _know(s, A)
        self.assertEqual(self._run(s), 0)
        self.assertEqual((s.pick_calls, len(s.launches())), ([], 1))
        self._assert_ran_out_for(s, A, "c5", THIRD_PARTY_SECONDS)

    def test_a_turn_that_goes_through_clears_the_state_but_not_the_fact(self) -> None:
        events = [third_party_event(0.1), {"after": 0.5, "reason": "NO_TOOL_CALL"}]
        steps = [{"events": events, "exit_after": 1.2}]
        s = Scenario(self, steps, anchor=B, pinned=True, ledger=True)
        _know(s, B)
        self._run(s)
        self.assertEqual(s.status()["state"], "running")
        self._assert_ran_out_for(s, B, "c5", THIRD_PARTY_SECONDS)

    def test_the_same_limit_met_again_is_told_once(self) -> None:
        steps = [{"events": [third_party_event(0.15), third_party_event(0.6)], "exit_after": 1.4}]
        s = Scenario(self, steps, anchor=B, pinned=True, ledger=True)
        _know(s, B)
        self._run(s)
        self.assertEqual((s.status()["state"], len(s.alerts)), ("exhausted", 1))

    @unittest.skipIf(sys.platform == "win32", "the status line helper is a POSIX shell script")
    def test_the_status_line_redrawn_after_the_error_does_not_undo_it(self) -> None:
        # agy still shows the window as unused when it redraws its status line after the error.
        redrawn = {"after": 0.8, "payload": status_payload(B, gemini_5h_left=0.2)}
        steps = [
            {"events": [third_party_event()], "status_refreshes": [redrawn], "exit_after": 1.2}
        ]
        s = Scenario(self, steps, anchor=B, pinned=True, ledger=True, live=True)
        _know(s, B)
        self._run(s)
        self._assert_ran_out_for(s, B, "c5", THIRD_PARTY_SECONDS)
        # What else it showed was taken in: the redraw was read, and the window kept its figure.
        self.assertEqual(_cached(s, B, "g5").pct, 20)


class AccountLimitTest(unittest.TestCase):
    def test_it_is_written_down_before_the_session_moves_on(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice(B, 90)],
            anchor=A,
            ledger=True,
        )
        _know(s, A)
        calls = mock.Mock()
        real_set, real_save = SessionStatus.set, UsageCache.save
        with (
            mock.patch.object(SessionStatus, "set", autospec=True, side_effect=real_set) as set_,
            mock.patch.object(UsageCache, "save", autospec=True, side_effect=real_save) as save,
        ):
            calls.attach_mock(set_, "set")
            calls.attach_mock(save, "save")
            started = time.time()
            self.assertEqual(s.run()[0], 0)
        order = [(name, args[1] if name == "set" else "") for name, args, _ in calls.mock_calls]
        # The app reads the cache when it sees the session switch: it must find the news there.
        self.assertLess(order.index(("save", "")), order.index(("set", "switching")))
        window = _cached(s, A, "g5")
        ends = reset_epoch(window.reset)
        assert ends is not None
        self.assertEqual(window.pct, 0)
        self.assertAlmostEqual(ends, started + 33 * 60 + 32, delta=30)
        # And the session moved on exactly as before.
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"], second["argv"]), (A, B, RESUME))


if __name__ == "__main__":
    unittest.main()
