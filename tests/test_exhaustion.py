"""A quota error: the window it ran out, the quota cache it reaches, and what the user is told."""

from __future__ import annotations

import threading
import unittest
from datetime import datetime, timezone
from unittest import mock

from agylib import quota
from agylib.events import StopEvent, Verdict
from agylib.exhaustion import Exhausted, QuotaIncidents, QuotaLedger, exhausted_by, limit_family
from agylib.journal import Journal
from agylib.quota import AccountQuota, Bucket
from agylib.usage_cache import UsageCache, advance
from tests.refresh_harness import RefreshHarness
from tests.scenario import QUOTA, THIRD_PARTY
from tests.support import ACCOUNTS, FIXTURES
from tests.tmpdir import TempDirTestCase

# The moment agy refused the captured third-party request: with its 4h59m45s the window ends at
# 16:41:44, the end the status line of that very session reported.
NOW = datetime(2026, 12, 7, 11, 41, 59, 716000, tzinfo=timezone.utc).timestamp()
THIRD_PARTY_WINDOW = Bucket(0, "2026-12-07T16:41:44Z")
EMAIL = "a@x.com"
_USAGE = quota.parse_usage((FIXTURES / "usage_real.json").read_text(encoding="utf-8"))
assert _USAGE is not None
KNOWN = AccountQuota("ok", _USAGE.buckets(), _USAGE.members)


def _event(error: str, model: str = "claude-opus-5-5-high") -> StopEvent:
    return StopEvent("conv-1", model, "ERROR", error)


class ExhaustedByTest(unittest.TestCase):
    def test_the_captured_third_party_error_names_the_window_that_status_line_ended(self) -> None:
        gone = exhausted_by(_event(THIRD_PARTY), Verdict.THIRD_PARTY, NOW)
        assert gone is not None
        self.assertEqual((gone.bucket, gone.until), ("c5", NOW + 17985))
        self.assertEqual(gone.reset, THIRD_PARTY_WINDOW.reset)

    def test_a_third_party_limit_is_claude_whichever_model_was_running(self) -> None:
        for model in ("gemini-3.8-flash-high", "mystery-model"):
            gone = exhausted_by(_event(THIRD_PARTY, model), Verdict.THIRD_PARTY, NOW)
            assert gone is not None, model
            self.assertEqual(gone.bucket, "c5", model)
        self.assertEqual(limit_family(_event(THIRD_PARTY), Verdict.THIRD_PARTY), "claude")
        self.assertEqual(
            limit_family(_event(QUOTA, "gemini-3.8-flash-high"), Verdict.QUOTA), "gemini"
        )
        self.assertIsNone(limit_family(_event(QUOTA, "mystery-model"), Verdict.QUOTA))

    def test_an_error_of_the_account_is_about_the_family_of_the_running_model(self) -> None:
        for model, bucket in (
            ("gemini-3.8-flash-high", "g5"),
            ("claude-opus-5-5-high", "c5"),
            ("gpt-oss-120b-medium", "c5"),
        ):
            gone = exhausted_by(_event(QUOTA, model), Verdict.QUOTA, NOW)
            assert gone is not None, model
            self.assertEqual((gone.bucket, gone.until), (bucket, NOW + 2012), model)

    def test_the_time_left_tells_which_window_it_is(self) -> None:
        five_hours, week = 5 * 3600, 7 * 86400
        for left, bucket in (
            (60, "c5"),
            (five_hours, "c5"),
            (five_hours + 300, "c5"),
            (five_hours + 301, "cw"),
            (2 * 86400, "cw"),
            (week, "cw"),
            (week + 300, "cw"),
        ):
            gone = exhausted_by(_event(f"Resets in {left}s."), Verdict.THIRD_PARTY, NOW)
            assert gone is not None, left
            self.assertEqual((gone.bucket, gone.until), (bucket, NOW + left), left)

    def test_an_error_that_names_no_window_or_no_time_names_none(self) -> None:
        self.assertIsNone(exhausted_by(_event("quota reached"), Verdict.THIRD_PARTY, NOW))
        # No window lasts longer than a week, and no such countdown may reach the clock.
        for left in ("168h6m", "99999999999999999999h"):
            error = f"Resets in {left}."
            self.assertIsNone(exhausted_by(_event(error), Verdict.THIRD_PARTY, NOW), left)
        self.assertIsNone(exhausted_by(_event(QUOTA, "mystery-model"), Verdict.QUOTA, NOW))
        for verdict in (Verdict.IGNORE, Verdict.SUSPECT):
            self.assertIsNone(exhausted_by(_event(THIRD_PARTY), verdict, NOW), verdict)


class QuotaLedgerTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "quota.json"
        UsageCache({EMAIL: advance(None, KNOWN, NOW - 600)}, self.path).save()
        self.ledger = QuotaLedger(lambda: [EMAIL, "b@x.com"], self.path)
        self.gone = Exhausted("c5", NOW + 17985)

    def _known(self, email: str = EMAIL) -> AccountQuota | None:
        entry = UsageCache.load(self.path).get(email)
        return entry.latest.quota if entry else None

    def test_the_window_that_ran_out_is_written_and_the_rest_is_kept(self) -> None:
        self.ledger.record(EMAIL, self.gone, NOW)
        known = self._known()
        assert known is not None
        self.assertEqual(known.buckets["c5"], THIRD_PARTY_WINDOW)
        self.assertEqual(known.buckets["g5"], KNOWN.buckets["g5"])
        entry = UsageCache.load(self.path).get(EMAIL)
        assert entry is not None
        self.assertEqual(entry.latest.at, NOW)

    def test_the_account_is_written_as_the_list_spells_it(self) -> None:
        self.ledger.record("A@X.com", self.gone, NOW)
        known = self._known()
        assert known is not None
        self.assertEqual(known.buckets["c5"], THIRD_PARTY_WINDOW)
        self.assertIsNone(self._known("A@X.com"))

    def test_an_account_that_is_not_listed_leaves_the_cache_as_it_was(self) -> None:
        before = self.path.read_bytes()
        self.ledger.record("stranger@x.com", self.gone, NOW)
        self.ledger.record("", self.gone, NOW)
        self.assertEqual(self.path.read_bytes(), before)

    def test_an_account_whose_quota_was_never_known_is_left_for_its_own_probe(self) -> None:
        self.ledger.record("b@x.com", self.gone, NOW)
        self.assertIsNone(self._known("b@x.com"))


class QuotaIncidentsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.alerts: list[str] = []
        self.path = self.tmp / "quota.json"
        UsageCache({EMAIL: advance(None, KNOWN, NOW - 600)}, self.path).save()
        self.journal = Journal(self.tmp / "journal.log", self.alerts.append)
        self.incidents = QuotaIncidents(self.journal, QuotaLedger(lambda: [EMAIL], self.path))

    def _bucket(self, key: str) -> Bucket:
        entry = UsageCache.load(self.path).get(EMAIL)
        assert entry is not None
        return entry.latest.quota.buckets[key]

    def _news(self, error: str, now: float, account: str = EMAIL) -> bool:
        return self.incidents.is_news(_event(error), Verdict.THIRD_PARTY, account, now)

    def test_a_third_party_limit_is_written_down_and_told_by_the_supervisor(self) -> None:
        self.incidents.handle(_event(THIRD_PARTY), Verdict.THIRD_PARTY, EMAIL, NOW)
        self.assertEqual(self._bucket("c5"), THIRD_PARTY_WINDOW)
        self.assertEqual(self.alerts, [])

    def test_a_third_party_limit_is_news_once_until_its_window_ends(self) -> None:
        self.assertTrue(self._news(THIRD_PARTY, NOW))
        for later in (0, 60, 3600):
            self.assertFalse(self._news(THIRD_PARTY, NOW + later), later)
        self.assertTrue(self._news(THIRD_PARTY, NOW + 17985))

    def test_another_window_or_another_account_is_news_again(self) -> None:
        self.assertTrue(self._news(THIRD_PARTY, NOW))
        weekly = "Resets in 70h12m."
        self.incidents.handle(_event(weekly), Verdict.THIRD_PARTY, EMAIL, NOW + 1)
        self.assertEqual(self._bucket("cw").pct, 0)
        self.assertTrue(self._news(weekly, NOW + 1))
        self.assertTrue(self._news(THIRD_PARTY, NOW + 2, account="b@x.com"))

    def test_a_limit_with_no_time_is_news_every_time_and_writes_nothing(self) -> None:
        before = self.path.read_bytes()
        for _ in range(2):
            self.assertTrue(self._news("quota", NOW))
            self.incidents.handle(_event("quota"), Verdict.THIRD_PARTY, EMAIL, NOW)
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_limit_of_the_account_is_written_down_and_news_every_time(self) -> None:
        quota_error = _event(QUOTA, "gemini-3.8-flash-high")
        self.incidents.handle(quota_error, Verdict.QUOTA, EMAIL, NOW)
        self.assertEqual(self._bucket("g5"), Bucket(0, "2026-12-07T12:15:31Z"))
        self.assertEqual(self.alerts, [])
        for later in (0, 60):
            self.assertTrue(self.incidents.is_news(quota_error, Verdict.QUOTA, EMAIL, NOW + later))

    def test_errors_that_name_no_window_write_nothing(self) -> None:
        before = self.path.read_bytes()
        for verdict in (Verdict.IGNORE, Verdict.SUSPECT):
            self.incidents.handle(_event(THIRD_PARTY), verdict, EMAIL, NOW)
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_wording_nobody_knows_is_warned_about_once(self) -> None:
        for error in ("HTTP 429 rate limit", "HTTP 429 rate limit", "quota gone"):
            self.incidents.handle(_event(error), Verdict.SUSPECT, EMAIL, NOW)
        self.assertEqual(self.alerts, ["额度可能已用完，但没能确认原因，自动切换没有启动"] * 2)

    def test_without_a_ledger_nothing_is_written_and_the_news_is_still_judged(self) -> None:
        before = self.path.read_bytes()
        incidents = QuotaIncidents(self.journal)
        incidents.handle(_event(THIRD_PARTY), Verdict.THIRD_PARTY, EMAIL, NOW)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(incidents.is_news(_event(THIRD_PARTY), Verdict.THIRD_PARTY, EMAIL, NOW))


_WAIT_SECONDS = 10.0


class LedgerBesideRefreshTest(RefreshHarness):
    def test_a_refresh_saving_beside_the_ledger_does_not_undo_its_window(self) -> None:
        self._seed_settled_quota()
        window = Exhausted("c5", self.now + 3600)
        ledger = QuotaLedger(lambda: ACCOUNTS, self.cache_path)
        asked, go_on = threading.Event(), threading.Event()
        record = UsageCache.record

        def record_with_pause(
            cache: UsageCache, email: str, quota: AccountQuota, at: float
        ) -> None:
            # The refresh has read the cache and waits here, before it saves that copy of it.
            if email == ACCOUNTS[1]:
                asked.set()
                go_on.wait(_WAIT_SECONDS)
            record(cache, email, quota, at)

        with mock.patch.object(UsageCache, "record", record_with_pause):
            refreshing = threading.Thread(
                target=self._refresh,
                args=([ACCOUNTS[1]],),
                kwargs={"force": True, "with_models": False, "retain_accounts": ACCOUNTS},
            )
            refreshing.start()
            self.assertTrue(asked.wait(_WAIT_SECONDS))
            writing = threading.Thread(
                target=ledger.record, args=(ACCOUNTS[0], window, self.now - 1)
            )
            writing.start()
            writing.join(0.5)
            self.assertTrue(writing.is_alive())  # the ledger's change waits for the refresh's save
            go_on.set()
            refreshing.join(_WAIT_SECONDS)
            writing.join(_WAIT_SECONDS)
        entry = UsageCache.load(self.cache_path).get(ACCOUNTS[0])
        assert entry is not None
        self.assertEqual(entry.latest.quota.buckets["c5"], Bucket(0, window.reset))


if __name__ == "__main__":
    unittest.main()
