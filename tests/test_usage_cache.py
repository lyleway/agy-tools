from __future__ import annotations

import json
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from unittest import mock

from agylib import quota
from agylib.backoff import MAX_RETRY_AFTER_SECONDS, RETRY_AFTER_SECONDS
from agylib.quota import AccountQuota, Bucket
from agylib.usage_cache import (
    CACHE_TTL_SECONDS,
    CACHE_VERSION,
    REFUSAL_TTL_SECONDS,
    AccountView,
    CacheBusyError,
    Entry,
    Snapshot,
    UsageCache,
    advance,
    needs_probe,
    updating,
)
from tests.support import FIXTURES

USAGE = quota.parse_usage((FIXTURES / "usage_real.json").read_text(encoding="utf-8"))
assert USAGE is not None
OK = AccountQuota("ok", USAGE.buckets(), USAGE.members)
TIMEOUT = AccountQuota("timeout")
# Google's refusal of the account itself, and of the location it sees (which follows the network).
REFUSAL = AccountQuota("ineligible")
REGION = AccountQuota("unsupported_region")
# Answers about the account that are not quota.
SETTLED = (REFUSAL, REGION, AccountQuota("no_keychain"))
NOW = 10_000.0


class AdvanceTest(unittest.TestCase):
    def test_success_resets_the_failure_streak_and_becomes_the_good_snapshot(self) -> None:
        failed = advance(advance(None, TIMEOUT, 1.0), TIMEOUT, 2.0)
        entry = advance(failed, OK, 3.0)
        self.assertEqual(entry, Entry(Snapshot(OK, 3.0), good=Snapshot(OK, 3.0), failures=0))

    def test_failure_keeps_the_last_good_snapshot_and_counts(self) -> None:
        good = advance(None, OK, 1.0)
        once = advance(good, TIMEOUT, 2.0)
        twice = advance(once, AccountQuota("auth_failed"), 3.0)
        self.assertEqual(once, Entry(Snapshot(TIMEOUT, 2.0), good=Snapshot(OK, 1.0), failures=1))
        self.assertEqual(twice.good, Snapshot(OK, 1.0))
        self.assertEqual((twice.latest.quota.status, twice.failures), ("auth_failed", 2))

    def test_first_failure_has_nothing_to_fall_back_on(self) -> None:
        self.assertEqual(advance(None, TIMEOUT, 1.0), Entry(Snapshot(TIMEOUT, 1.0), None, 1))

    def test_settled_answer_supersedes_older_data_and_streak(self) -> None:
        previous = advance(advance(None, OK, 1.0), TIMEOUT, 2.0)
        for settled in SETTLED:
            self.assertEqual(advance(previous, settled, 3.0), Entry(Snapshot(settled, 3.0)))


class NeedsProbeTest(unittest.TestCase):
    def _needs(
        self,
        entry: Entry | None,
        *,
        requested_at: float = NOW,
        force: bool = False,
        need_report: bool = False,
    ) -> bool:
        return needs_probe(entry, NOW, requested_at, force, need_report=need_report)

    def test_unknown_account_is_probed(self) -> None:
        self.assertTrue(self._needs(None))

    def test_quota_a_refused_location_and_missing_login_live_for_the_ttl(self) -> None:
        for quota_ in (OK, REGION, AccountQuota("no_keychain")):
            young = advance(None, quota_, NOW - CACHE_TTL_SECONDS + 1)
            old = advance(None, quota_, NOW - CACHE_TTL_SECONDS)
            self.assertFalse(self._needs(young), quota_.status)
            self.assertTrue(self._needs(old), quota_.status)

    def test_the_refusal_of_the_account_itself_lives_for_a_day(self) -> None:
        # Well past the quota TTL, still answered by the cache.
        self.assertFalse(self._needs(advance(None, REFUSAL, NOW - CACHE_TTL_SECONDS * 10)))
        young = advance(None, REFUSAL, NOW - REFUSAL_TTL_SECONDS + 1)
        old = advance(None, REFUSAL, NOW - REFUSAL_TTL_SECONDS)
        self.assertFalse(self._needs(young))
        self.assertTrue(self._needs(old))

    def test_force_asks_a_refusal_again(self) -> None:
        for quota_ in (REFUSAL, REGION):
            fresh = advance(None, quota_, NOW - 5)
            self.assertFalse(self._needs(fresh), quota_.status)
            self.assertTrue(self._needs(fresh, force=True), quota_.status)

    def test_a_caller_needing_a_report_asks_again_whatever_else_is_cached(self) -> None:
        for answer in (*SETTLED, TIMEOUT, AccountQuota("auth_failed")):
            fresh = advance(None, answer, NOW - 5)
            self.assertFalse(self._needs(fresh), answer.status)
            self.assertTrue(self._needs(fresh, need_report=True), answer.status)

    def test_a_caller_needing_a_report_accepts_a_fresh_one(self) -> None:
        self.assertFalse(self._needs(advance(None, OK, NOW - 5), need_report=True))
        stale = advance(None, OK, NOW - CACHE_TTL_SECONDS)
        self.assertTrue(self._needs(stale, need_report=True))

    def test_a_probe_finished_after_the_request_answers_a_caller_needing_a_report(self) -> None:
        entry = advance(None, TIMEOUT, NOW - 1)
        self.assertFalse(self._needs(entry, requested_at=NOW - 2, need_report=True))
        self.assertTrue(self._needs(entry, requested_at=NOW, need_report=True))

    def test_failures_are_retried_sooner(self) -> None:
        young = advance(None, TIMEOUT, NOW - RETRY_AFTER_SECONDS + 1)
        old = advance(None, TIMEOUT, NOW - RETRY_AFTER_SECONDS)
        self.assertFalse(self._needs(young))
        self.assertTrue(self._needs(old))

    def test_each_consecutive_failure_doubles_the_wait_up_to_the_cap(self) -> None:
        waits = [60, 120, 240, 480, 960, MAX_RETRY_AFTER_SECONDS, MAX_RETRY_AFTER_SECONDS]
        for failures, wait in enumerate(waits, 1):
            young = Entry(Snapshot(TIMEOUT, NOW - wait + 1), failures=failures)
            old = Entry(Snapshot(TIMEOUT, NOW - wait), failures=failures)
            self.assertFalse(self._needs(young), failures)
            self.assertTrue(self._needs(old), failures)

    def test_an_odd_failure_count_in_the_file_still_gives_a_sane_wait(self) -> None:
        # A hand-edited cache must neither retry at once nor build an astronomical number.
        for failures, wait in ((0, RETRY_AFTER_SECONDS), (10**9, MAX_RETRY_AFTER_SECONDS)):
            young = Entry(Snapshot(TIMEOUT, NOW - wait + 1), failures=failures)
            old = Entry(Snapshot(TIMEOUT, NOW - wait), failures=failures)
            self.assertFalse(self._needs(young), failures)
            self.assertTrue(self._needs(old), failures)

    def test_a_failure_with_stale_good_data_is_still_retried_on_the_short_clock(self) -> None:
        entry = advance(advance(None, OK, NOW - 5000), TIMEOUT, NOW - RETRY_AFTER_SECONDS)
        self.assertTrue(self._needs(entry))

    def test_force_probes_fresh_data_too(self) -> None:
        fresh = advance(None, OK, NOW - 5)
        self.assertFalse(self._needs(fresh))
        self.assertTrue(self._needs(fresh, force=True))

    def test_a_probe_finished_after_the_request_answers_it_even_when_forced(self) -> None:
        entry = advance(None, TIMEOUT, NOW - 1)
        self.assertFalse(self._needs(entry, requested_at=NOW - 2, force=True))
        self.assertTrue(self._needs(entry, requested_at=NOW, force=True))

    def test_a_probe_finished_exactly_at_the_request_counts_as_after_it(self) -> None:
        entry = advance(None, TIMEOUT, NOW - 5)
        self.assertFalse(self._needs(entry, requested_at=NOW - 5, force=True))

    def test_entry_dated_in_the_future_is_distrusted(self) -> None:
        self.assertTrue(self._needs(advance(None, OK, NOW + 3600)))
        self.assertTrue(self._needs(advance(None, OK, NOW + 3600), requested_at=NOW - 5000))


class ViewTest(unittest.TestCase):
    def _cache(self, **entries: Entry) -> UsageCache:
        return UsageCache({f"{name}@x.com": entry for name, entry in entries.items()})

    def test_views_follow_the_account_order_given(self) -> None:
        cache = self._cache(a=advance(None, OK, NOW), b=advance(None, TIMEOUT, NOW))
        self.assertEqual(list(cache.views(["b@x.com", "a@x.com"], NOW)), ["b@x.com", "a@x.com"])

    def test_current_answer_is_shown_as_is(self) -> None:
        cache = self._cache(
            ok=advance(None, OK, NOW - 100),
            gone=advance(None, AccountQuota("ineligible"), NOW),
            bad=advance(advance(None, TIMEOUT, NOW - 200), TIMEOUT, NOW - 100),
        )
        views = cache.views(["ok@x.com", "gone@x.com", "bad@x.com"], NOW)
        self.assertEqual(views["ok@x.com"], AccountView(OK))
        self.assertEqual(views["gone@x.com"], AccountView(AccountQuota("ineligible")))
        self.assertEqual(views["bad@x.com"], AccountView(TIMEOUT, failures=2))

    def test_failure_after_success_shows_the_old_data_as_stale(self) -> None:
        entry = advance(advance(None, OK, NOW - 900), TIMEOUT, NOW - 60)
        view = self._cache(a=entry).views(["a@x.com"], NOW)["a@x.com"]
        self.assertEqual(view, AccountView(OK, stale_for=900, failure=TIMEOUT, failures=1))

    def test_age_is_that_of_the_oldest_probe(self) -> None:
        cache = self._cache(a=advance(None, OK, NOW - 30), b=advance(None, OK, NOW - 125))
        self.assertEqual(cache.age_seconds(["a@x.com", "b@x.com"], NOW), 125)
        self.assertEqual(cache.age_seconds(["a@x.com"], NOW), 30)
        self.assertEqual(cache.age_seconds([], NOW), 0)

    def test_age_never_goes_negative(self) -> None:
        self.assertEqual(
            self._cache(a=advance(None, OK, NOW + 50)).age_seconds(["a@x.com"], NOW), 0
        )

    def test_ranking_uses_the_last_good_answer_while_probes_fail(self) -> None:
        cache = self._cache(
            a=advance(advance(None, OK, 1.0), TIMEOUT, 2.0),
            b=advance(None, TIMEOUT, 2.0),
            c=advance(None, OK, 3.0),
        )
        self.assertEqual(cache.last_known(), {"a@x.com": OK, "b@x.com": TIMEOUT, "c@x.com": OK})

    def test_retain_forgets_accounts_that_are_gone(self) -> None:
        cache = self._cache(a=advance(None, OK, NOW), b=advance(None, OK, NOW))
        cache.retain(["b@x.com", "other@x.com"])
        self.assertEqual(list(cache.last_known()), ["b@x.com"])


class PersistenceTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sub" / "quota_cache.json"

    def _entries(self) -> dict[str, Entry]:
        return {
            "ok@x.com": advance(None, OK, 100.0),
            "stale@x.com": advance(advance(None, OK, 50.0), TIMEOUT, 100.0),
            "bad@x.com": advance(
                advance(None, TIMEOUT, 90.0), AccountQuota("error", message="x"), 100.0
            ),
            "gone@x.com": advance(None, AccountQuota("ineligible"), 100.0),
        }

    def test_round_trip_and_atomic_write(self) -> None:
        UsageCache(self._entries(), self.path).save()
        loaded = UsageCache.load(self.path)
        for email, entry in self._entries().items():
            self.assertEqual(loaded.get(email), entry, email)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["quota_cache.json"])

    def test_a_successful_latest_probe_is_not_stored_twice(self) -> None:
        UsageCache({"a@x.com": advance(None, OK, 1.0)}, self.path).save()
        stored = json.loads(self.path.read_text(encoding="utf-8"))["accounts"]["a@x.com"]
        self.assertEqual(sorted(stored), ["at", "result"])

    def test_missing_or_unusable_files_give_an_empty_cache(self) -> None:
        self.assertEqual(UsageCache.load(self.path).last_known(), {})
        self.path.parent.mkdir(parents=True)
        original_format = '{"timestamp": 5, "data": {"a@x.com": {"status": "ok"}}}'
        for content in ("", "{", "[]", '{"accounts": []}', original_format):
            self.path.write_text(content, encoding="utf-8")
            self.assertEqual(UsageCache.load(self.path).last_known(), {}, content)

    def test_bad_entries_are_dropped_one_by_one(self) -> None:
        UsageCache(self._entries(), self.path).save()
        content = json.loads(self.path.read_text(encoding="utf-8"))
        accounts = content["accounts"]
        accounts["no-time@x.com"] = {"result": {"status": "ok"}}
        accounts["bool-time@x.com"] = {"at": True, "result": {"status": "ok"}}
        accounts["bad-status@x.com"] = {"at": 1, "result": {"status": "weird"}}
        for name, failures in (("negative", -1), ("bool", True), ("text", "2")):
            result = {"status": "timeout"}
            accounts[f"{name}-count@x.com"] = {"at": 1, "result": result, "failures": failures}
        accounts["not-a-dict@x.com"] = 7
        self.path.write_text(json.dumps(content), encoding="utf-8")
        self.assertEqual(sorted(UsageCache.load(self.path).last_known()), sorted(self._entries()))

    def test_updating_refuses_when_another_process_holds_the_cache_lock(self) -> None:
        with mock.patch("agylib.usage_cache.wait_exclusive") as lock:
            lock.return_value.__enter__.return_value = False
            with self.assertRaises(CacheBusyError), updating(self.path):
                pass

    def test_unwritable_location_is_not_an_error(self) -> None:
        self.path.parent.parent.mkdir(parents=True, exist_ok=True)
        self.path.parent.write_text("a file where the directory should be", encoding="utf-8")
        UsageCache(self._entries(), self.path).save()
        self.assertTrue(self.path.parent.is_file())

    def _write_cached_by(self, version: int | None, accounts: Mapping[str, object]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        content: dict[str, object] = {"accounts": accounts}
        if version is not None:
            content["version"] = version
        self.path.write_text(json.dumps(content), encoding="utf-8")

    def test_nothing_another_cache_version_wrote_is_trusted(self) -> None:
        rejected = AccountQuota("auth_failed", message="invalid_client").to_json()
        tiered = AccountQuota("ok", OK.buckets, OK.members, tier_id="g1-pro-tier").to_json()
        outcomes = {
            "ok": OK.to_json(),
            "tiered": tiered,
            "ineligible": AccountQuota("ineligible").to_json(),
            "region": AccountQuota("unsupported_region").to_json(),
            "rejected": rejected,
            "offline": TIMEOUT.to_json(),
            "keychain": AccountQuota("no_keychain").to_json(),
        }
        accounts = {
            f"{name}@x.com": {"at": NOW - 5, "result": result, "failures": 3}
            for name, result in outcomes.items()
        }
        accounts["rejected@x.com"]["good"] = {"at": NOW - 900, "result": OK.to_json()}
        for version in (None, 2, CACHE_VERSION - 1):
            self._write_cached_by(version, accounts)
            loaded = UsageCache.load(self.path)
            for name in outcomes:
                with self.subTest(version=version, outcome=name):
                    entry = loaded.get(f"{name}@x.com")
                    assert entry is not None
                    # Due at once, inside any refusal lifetime or backoff, and the failures it
                    # counted are forgotten.
                    self.assertTrue(needs_probe(entry, NOW, NOW, force=False))
                    self.assertEqual(entry.failures, 0)
            kept = loaded.get("rejected@x.com")
            assert kept is not None
            self.assertEqual(kept.good, Snapshot(OK, NOW - 900))

    def test_what_the_current_cache_version_wrote_is_trusted(self) -> None:
        refused = {"at": NOW - 5, "result": AccountQuota("ineligible").to_json()}
        offline = {"at": NOW - 5, "result": TIMEOUT.to_json(), "failures": 1}
        self._write_cached_by(CACHE_VERSION, {"refused@x.com": refused, "offline@x.com": offline})

        loaded = UsageCache.load(self.path)
        self.assertFalse(needs_probe(loaded.get("refused@x.com"), NOW, NOW, force=False))
        self.assertFalse(needs_probe(loaded.get("offline@x.com"), NOW, NOW, force=False))
        offline_entry = loaded.get("offline@x.com")
        assert offline_entry is not None
        self.assertEqual(offline_entry.failures, 1)

    def test_the_version_is_written_once_no_distrusted_entry_remains(self) -> None:
        old = {"at": NOW - 5, "result": AccountQuota("ineligible").to_json()}
        self._write_cached_by(2, {"a@x.com": old, "b@x.com": old})
        loaded = UsageCache.load(self.path)

        # While one entry is still distrusted the version stays unset, so a reload distrusts
        # them all again instead of trusting entries nobody has probed yet.
        loaded.record("a@x.com", AccountQuota("ineligible"), NOW + 1)
        loaded.save()
        self.assertNotIn("version", json.loads(self.path.read_text(encoding="utf-8")))

        loaded.record("b@x.com", OK, NOW + 1)
        loaded.save()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["version"], CACHE_VERSION)
        reloaded = UsageCache.load(self.path)
        for email in ("a@x.com", "b@x.com"):
            with self.subTest(email=email):
                self.assertFalse(needs_probe(reloaded.get(email), NOW + 2, NOW + 2, force=False))
        self.assertEqual(reloaded.get("a@x.com"), loaded.get("a@x.com"))


class ExhaustTest(unittest.TestCase):
    RESET = "2026-12-07T16:41:44Z"

    def _known(self, cache: UsageCache) -> AccountQuota:
        entry = cache.get("a@x.com")
        assert entry is not None
        return entry.latest.quota

    def test_the_window_that_ran_out_is_empty_until_its_reset_and_the_rest_is_kept(self) -> None:
        cache = UsageCache({"a@x.com": advance(None, OK, 1.0)})
        self.assertTrue(cache.exhaust("a@x.com", "c5", self.RESET, NOW))
        known = self._known(cache)
        self.assertEqual(known.buckets["c5"], Bucket(0, self.RESET))
        self.assertEqual(
            {key: bucket for key, bucket in known.buckets.items() if key != "c5"},
            {key: bucket for key, bucket in OK.buckets.items() if key != "c5"},
        )
        self.assertEqual(known.members, OK.members)
        self.assertEqual(
            cache.get("a@x.com"), Entry(Snapshot(known, NOW), good=Snapshot(known, NOW))
        )

    def test_a_failed_probe_gives_way_to_the_last_good_report_it_builds_on(self) -> None:
        cache = UsageCache({"a@x.com": advance(advance(None, OK, 1.0), TIMEOUT, 2.0)})
        self.assertTrue(cache.exhaust("a@x.com", "g5", self.RESET, NOW))
        entry = cache.get("a@x.com")
        assert entry is not None
        self.assertEqual((entry.latest.quota.status, entry.failures), ("ok", 0))
        self.assertEqual(entry.latest.quota.buckets["g5"], Bucket(0, self.RESET))
        self.assertEqual(entry.latest.quota.buckets["gw"], OK.buckets["gw"])

    def test_an_account_whose_quota_is_not_known_is_left_for_its_own_probe(self) -> None:
        unknown = (
            advance(None, TIMEOUT, 1.0),
            *(advance(advance(None, OK, 1.0), settled, 2.0) for settled in SETTLED),
            Entry(Snapshot(OK, 1.0), good=Snapshot(OK, 1.0), legacy=True),
        )
        for entry in unknown:
            cache = UsageCache({"a@x.com": entry})
            self.assertFalse(cache.exhaust("a@x.com", "c5", self.RESET, NOW))
            self.assertEqual(cache.get("a@x.com"), entry)
        self.assertFalse(UsageCache().exhaust("a@x.com", "c5", self.RESET, NOW))
        self.assertEqual(UsageCache().last_known(), {})

    def test_it_survives_a_save_and_a_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quota.json"
            cache = UsageCache({"a@x.com": advance(None, OK, 1.0)}, path)
            cache.exhaust("a@x.com", "cw", self.RESET, NOW)
            cache.save()
            self.assertEqual(
                self._known(UsageCache.load(path)).buckets["cw"], Bucket(0, self.RESET)
            )


if __name__ == "__main__":
    unittest.main()
