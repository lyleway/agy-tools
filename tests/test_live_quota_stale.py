"""A status line that lags behind the account never undoes a window the cache knows ran out."""

from __future__ import annotations

import json
import os
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from agylib.exhaustion import Exhausted, QuotaLedger
from agylib.live_quota import LiveQuota
from agylib.quota import AccountQuota, Bucket
from agylib.usage_cache import UsageCache, advance
from tests.tmpdir import TempDirTestCase

_PAYLOAD = (Path(__file__).parent / "fixtures" / "status_payload.json").read_text(encoding="utf-8")
FIXTURE: dict[str, object] = json.loads(_PAYLOAD)
LIMITS: dict[str, dict[str, object]] = json.loads(_PAYLOAD)["quota"]
EMAIL = "a@x.com"
# The Claude / GPT 5-hour window ran out, as the quota cache was told when agy refused a request;
# its end is the one the real status line of that session gave. The Gemini 5-hour window is
# still running, with 60% left.
ENDS = "2026-12-07T16:41:44Z"
ENDS_AT = datetime(2026, 12, 7, 16, 41, 44, tzinfo=timezone.utc).timestamp()
GEMINI_ENDS = "2026-12-07T15:00:00Z"
UNUSED = "1970-01-01T00:00:00Z"
_WAIT_SECONDS = 10.0
KNOWN = AccountQuota(
    "ok",
    {
        "gw": Bucket(80, "2026-12-14T00:00:00Z"),
        "g5": Bucket(60, GEMINI_ENDS),
        "cw": Bucket(50, "2026-12-12T00:00:00Z"),
        "c5": Bucket(0, ENDS),
    },
)


def _status(limits: dict[str, tuple[float, str]]) -> str:
    """The payload fixture with `limits` (by agy's names) as what the status line reports."""
    changed = {
        name: {"remaining_fraction": fraction, "reset_time": reset}
        for name, (fraction, reset) in limits.items()
    }
    return json.dumps({**FIXTURE, "quota": {**LIMITS, **changed}})


class LaggingStatusLineTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cache_path = self.tmp / "quota.json"
        self.live_file = self.tmp / "live" / "1.json"
        self.live = LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.live_file,
            user_settings=None,
            cache_path=self.cache_path,
            accounts=lambda: [EMAIL],
        )
        self._know(KNOWN)

    def _know(self, quota: AccountQuota) -> None:
        UsageCache({EMAIL: advance(None, quota, ENDS_AT - 3600)}, self.cache_path).save()

    def _report(self, limits: dict[str, tuple[float, str]], at: float) -> None:
        """agy's status line hands over `limits` at `at`, and the session folds them in."""
        self.live_file.parent.mkdir(exist_ok=True)
        self.live_file.write_text(_status(limits), encoding="utf-8")
        os.utime(self.live_file, (at, at))
        self.live.sync()

    def _bucket(self, key: str) -> Bucket:
        entry = UsageCache.load(self.cache_path).get(EMAIL)
        assert entry is not None
        return entry.latest.quota.buckets[key]

    def test_a_window_still_shown_as_unused_does_not_undo_one_that_ran_out(self) -> None:
        self._report({"3p-5h": (1.0, UNUSED)}, ENDS_AT - 60)
        self.assertEqual(self._bucket("c5"), Bucket(0, ENDS))
        # What the status line is not behind on is taken as usual.
        self.assertEqual(self._bucket("g5"), Bucket(38, "2026-12-04T07:34:04Z"))

    def test_the_same_window_with_more_left_than_known_is_older_news(self) -> None:
        # The end the status line names may differ by seconds from the one the cache was told.
        for step, reset in enumerate((ENDS, "2026-12-07T16:42:10Z")):
            self._report({"3p-5h": (0.4, reset)}, ENDS_AT - 120 + step * 10)
            self.assertEqual(self._bucket("c5"), Bucket(0, ENDS), reset)

    def test_the_same_window_with_less_left_than_known_is_taken(self) -> None:
        self._report({"gemini-5h": (0.3, GEMINI_ENDS)}, ENDS_AT - 60)
        self.assertEqual(self._bucket("g5"), Bucket(30, GEMINI_ENDS))

    def test_a_window_named_to_end_somewhere_else_is_a_report_to_believe(self) -> None:
        later = "2026-12-07T21:41:44Z"
        self._report({"3p-5h": (0.4, later)}, ENDS_AT - 60)
        self.assertEqual(self._bucket("c5"), Bucket(40, later))

    def test_a_window_that_has_ended_is_no_longer_held(self) -> None:
        self._report({"3p-5h": (1.0, UNUSED)}, ENDS_AT + 60)
        self.assertEqual(self._bucket("c5"), Bucket(100, ""))

    def test_a_window_the_cache_knows_nothing_of_is_taken_from_the_status_line(self) -> None:
        self._know(AccountQuota("ok", {"gw": Bucket(80, ""), "c5": Bucket()}))
        self._report({"3p-5h": (1.0, UNUSED)}, ENDS_AT - 60)
        self.assertEqual(self._bucket("c5"), Bucket(100, ""))

    def test_a_fold_under_way_does_not_undo_what_the_ledger_writes_meanwhile(self) -> None:
        self._know(AccountQuota("ok", {**KNOWN.buckets, "c5": Bucket(100, "")}))
        loaded, go_on = threading.Event(), threading.Event()
        real_load = UsageCache.load

        def load_then_wait(path: Path) -> UsageCache:
            cache = real_load(path)
            if threading.current_thread() is folding:
                loaded.set()
                go_on.wait(_WAIT_SECONDS)
            return cache

        # The fold read the cache before the window ran out and is saved after it was written.
        folding = threading.Thread(
            target=self._report, args=({"3p-5h": (1.0, UNUSED)}, ENDS_AT - 60)
        )
        ledger = QuotaLedger(lambda: [EMAIL], self.cache_path)
        recording = threading.Thread(
            target=ledger.record, args=(EMAIL, Exhausted("c5", ENDS_AT), ENDS_AT - 30)
        )
        with mock.patch.object(UsageCache, "load", side_effect=load_then_wait):
            folding.start()
            self.assertTrue(loaded.wait(_WAIT_SECONDS))
            recording.start()
            recording.join(0.3)  # without turns taken, it is done by now
            go_on.set()
            folding.join(_WAIT_SECONDS)
            recording.join(_WAIT_SECONDS)
        self.assertEqual(self._bucket("c5"), Bucket(0, ENDS))


if __name__ == "__main__":
    unittest.main()
