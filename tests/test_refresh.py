"""refresh_stale: due filtering, lock-free concurrent probing, persistence, and backup sync."""

from __future__ import annotations

import json
import shutil
import threading
import unittest
from unittest import mock

from agylib import account_probe, probe, refresh
from agylib.accounts import BACKUP_SERVICE, AccountError, AccountStore
from agylib.backoff import RETRY_AFTER_SECONDS
from agylib.catalog import CATALOG_TTL_SECONDS, ModelCatalog
from agylib.errors import ProbeCancelledError
from agylib.probe import AgyResult
from agylib.quota import AccountQuota
from agylib.quota_observations import load as load_observations
from agylib.quota_observations import observations_path
from agylib.refresh import Progress
from agylib.token_slot import format_backup_payload, format_file_slot
from agylib.usage_cache import (
    CACHE_TTL_SECONDS,
    REFUSAL_TTL_SECONDS,
    UsageCache,
    advance,
)
from agylib.warmup import COOLDOWN_SECONDS
from tests.probe_results import GOOD, LOCATION_REFUSAL, LOGIN_PROMPT, REAL_USAGE, TIMED_OUT
from tests.refresh_harness import NOW, STANDARD_MODELS, A, B, C, RefreshHarness
from tests.support import ACCOUNTS, make_token


class RefreshTest(RefreshHarness):
    def test_probes_each_account_via_backup_without_touching_live_slot(self) -> None:
        progress: list[Progress] = []
        self._refresh(on_progress=progress.append)
        self.assertEqual(set(self.probed), set(ACCOUNTS))
        for email, raw in self.calls:
            self.assertEqual(raw, format_backup_payload(self.backup_token(email)))
        self.assertEqual(self.store.slot_raw(), self.live_raw)
        self.assertEqual(self.keychain.writes, [])
        self.assertEqual(len(progress), 3)
        self.assertEqual([p.position for p in progress], [1, 2, 3])
        self.assertEqual({p.total for p in progress}, {3})
        self.assertEqual({p.email for p in progress}, set(ACCOUNTS))

    def test_harvests_fresher_live_cli_slot_before_probing(self) -> None:
        refreshed_live = make_token(
            A, access="harvested-cli-at", refresh="refresh", expiry="2026-12-01T00:00:00Z"
        )
        with self.store.locked():
            self.store.write_slot(refreshed_live)
        self.live_raw = self.store.slot_raw()
        self.keychain.writes.clear()

        self._refresh([A])
        expected_backup = (BACKUP_SERVICE, A, format_backup_payload(self.live_raw or ""))
        self.assertIn(expected_backup, self.keychain.writes)
        self.assertIn("harvested-cli-at", format_file_slot(self.calls[0][1]))

    def test_answers_are_returned_and_persisted(self) -> None:
        cache = self._refresh()
        for email in ACCOUNTS:
            self.assertEqual(self._status(cache, email), ("ok", 0))
            self.assertEqual(UsageCache.load(self.cache_path).get(email), cache.get(email))

    def test_a_probe_records_its_rounded_readings_beside_the_cache(self) -> None:
        self._refresh()
        observations = load_observations(observations_path(self.cache_path))
        self.assertEqual({item.account for item in observations}, set(ACCOUNTS))
        self.assertTrue(all(not item.exact for item in observations))
        self.assertTrue(all(item.at_ms == round(NOW * 1000) for item in observations))
        self.assertTrue(any(item.bucket == "g5" for item in observations))

    def test_only_stale_accounts_are_probed(self) -> None:
        ok = account_probe.quota_from_result(GOOD)
        self._seed_cache(
            a=(ok, NOW - 10),
            b=(ok, NOW - CACHE_TTL_SECONDS),
            c=(AccountQuota("timeout"), NOW - RETRY_AFTER_SECONDS),
        )
        progress: list[Progress] = []
        self._refresh(on_progress=progress.append)
        self.assertEqual(set(self.probed), {B, C})
        self.assertEqual([p.total for p in progress], [2, 2])

    def test_force_reprobes_fresh_accounts_but_not_what_finished_after_the_request(self) -> None:
        ok = account_probe.quota_from_result(GOOD)
        self._seed_cache(a=(ok, NOW - 5), b=(ok, NOW - 5), c=(ok, NOW - 5))
        self._refresh(force=True)
        self.assertEqual(set(self.probed), set(ACCOUNTS))
        self.calls.clear()
        self.now = NOW + 100
        self._refresh(force=True, requested_at=NOW - 1)
        self.assertEqual(self.probed, [])

    def test_nothing_stale_means_no_probes_or_writes(self) -> None:
        ok = account_probe.quota_from_result(GOOD)
        self._seed_cache(a=(ok, NOW - 5), b=(ok, NOW - 5), c=(ok, NOW - 5))
        self._refresh()
        self.assertEqual((self.calls, self.keychain.writes), ([], []))

    def test_concurrent_session_holding_slot_lock_does_not_block_or_yield_refresh(self) -> None:
        other = AccountStore(self.keychain, self.lock_path)
        with other.locked():
            cache = self._refresh()
        self.assertEqual([self._status(cache, e) for e in ACCOUNTS], [("ok", 0)] * 3)
        self.assertEqual(self.store.slot_raw(), self.live_raw)

    def test_failed_probe_is_retried_once_after_the_pass_when_others_succeeded(self) -> None:
        self.script[B] = [LOGIN_PROMPT, GOOD]
        progress: list[Progress] = []
        cache = self._refresh(on_progress=progress.append)
        self.assertEqual(self.probed.count(B), 2)
        self.assertEqual(self.probed.count(A), 1)
        self.assertEqual(self.probed.count(C), 1)
        self.assertEqual(progress[-1], Progress(1, 1, B, True))
        self.assertEqual(self._status(cache, B), ("ok", 0))
        self.assertEqual(self.store.slot_raw(), self.live_raw)

    def test_failing_again_on_retry_counts_as_a_repeated_failure(self) -> None:
        self.script[B] = [LOGIN_PROMPT, TIMED_OUT, GOOD]
        cache = self._refresh()
        self.assertEqual(self.probed.count(B), 2)
        self.assertEqual(self._status(cache, B), ("timeout", 2))

    def test_only_failed_accounts_are_retried_and_only_once(self) -> None:
        self.script[A] = [TIMED_OUT, TIMED_OUT, TIMED_OUT]
        self.script[C] = [LOGIN_PROMPT, LOGIN_PROMPT, LOGIN_PROMPT]
        self._refresh()
        counts = (self.probed.count(A), self.probed.count(B), self.probed.count(C))
        self.assertEqual(counts, (2, 1, 2))

    def test_no_retry_when_every_probe_failed(self) -> None:
        for email in ACCOUNTS:
            self.script[email] = [TIMED_OUT, GOOD]
        cache = self._refresh()
        self.assertEqual(set(self.probed), set(ACCOUNTS))
        self.assertEqual(len(self.probed), 3)
        self.assertEqual([self._status(cache, e) for e in ACCOUNTS], [("timeout", 1)] * 3)

    def test_a_refused_location_still_proves_the_network_reaches_google(self) -> None:
        self.script[A] = [LOCATION_REFUSAL]
        self.script[B] = [TIMED_OUT, GOOD]
        self.script[C] = [TIMED_OUT, GOOD]
        cache = self._refresh()
        statuses = [self._status(cache, email) for email in ACCOUNTS]
        self.assertEqual(statuses, [("unsupported_region", 0), ("ok", 0), ("ok", 0)])

    def test_a_lone_account_is_retried_as_nothing_else_vouches_for_the_network(self) -> None:
        self.script[B] = [TIMED_OUT, GOOD]
        cache = self._refresh([B])
        self.assertEqual(self.probed, [B, B])
        self.assertEqual(self._status(cache, B), ("ok", 0))

    def test_settled_answers_are_final(self) -> None:
        self.script[B] = [AgyResult(1, "", "Account is not eligible"), GOOD]
        cache = self._refresh()
        self.assertEqual(len(self.probed), 3)
        self.assertEqual(self._status(cache, B), ("ineligible", 0))

    def test_a_refused_location_is_final_too(self) -> None:
        self.script[B] = [LOCATION_REFUSAL, GOOD]
        cache = self._refresh()
        self.assertEqual(len(self.probed), 3)
        self.assertEqual(self._status(cache, B), ("unsupported_region", 0))

    def test_a_refused_account_is_asked_again_only_after_a_day_or_when_forced(self) -> None:
        self.script[B] = [AgyResult(1, "", "Account is not eligible")] * 3
        self._refresh()
        self.assertEqual(set(self.probed), set(ACCOUNTS))

        self.calls.clear()
        self.now = NOW + CACHE_TTL_SECONDS + 1
        self._refresh()
        self.assertEqual(set(self.probed), {A, C})

        self.calls.clear()
        self.now = NOW + REFUSAL_TTL_SECONDS + 1
        self._refresh()
        self.assertEqual(set(self.probed), set(ACCOUNTS))

        self.calls.clear()
        self.now += 1
        self._refresh(force=True)
        self.assertEqual(set(self.probed), set(ACCOUNTS))

    def test_a_refused_location_is_asked_again_like_a_report(self) -> None:
        # The location Google sees follows the network, which can change within the hour.
        self.script[B] = [LOCATION_REFUSAL, GOOD]
        self._refresh()

        self.calls.clear()
        self.now = NOW + CACHE_TTL_SECONDS + 1
        cache = self._refresh()
        self.assertEqual(set(self.probed), set(ACCOUNTS))
        self.assertEqual(self._status(cache, B), ("ok", 0))

    def test_a_caller_needing_a_report_asks_again_whatever_the_cache_holds_instead(self) -> None:
        ok = account_probe.quota_from_result(GOOD)
        refused = account_probe.quota_from_result(LOCATION_REFUSAL)
        self._seed_cache(
            a=(ok, NOW - 5), b=(refused, NOW - 5), c=(AccountQuota("timeout"), NOW - 5)
        )
        self._refresh()
        self.assertEqual(self.probed, [])

        cache = self._refresh(need_report=True)
        self.assertEqual(set(self.probed), {B, C})
        self.assertEqual([self._status(cache, e) for e in ACCOUNTS], [("ok", 0)] * 3)

    def test_each_answer_is_saved_as_it_arrives(self) -> None:
        a_saved = threading.Event()
        orig_save = UsageCache.save

        def interrupt_b(email: str) -> None:
            if email == B:
                a_saved.wait(5)
                raise KeyboardInterrupt

        def save_wrapper(self_cache: UsageCache) -> None:
            orig_save(self_cache)
            if self_cache.get(A) is not None:
                a_saved.set()

        self.before_probe = interrupt_b
        with (
            mock.patch.object(UsageCache, "save", autospec=True, side_effect=save_wrapper),
            self.assertRaises(KeyboardInterrupt),
        ):
            self._refresh([A, B])
        saved = UsageCache.load(self.cache_path)
        self.assertIsNotNone(saved.get(A))
        self.assertIsNone(saved.get(B))
        self.assertEqual(self.store.slot_raw(), self.live_raw)

    def test_a_failed_probe_does_not_discard_older_data(self) -> None:
        ok = account_probe.quota_from_result(GOOD)
        self._seed_cache(b=(ok, NOW - CACHE_TTL_SECONDS))
        self.script[B] = [TIMED_OUT, TIMED_OUT]
        cache = self._refresh([B])
        entry = cache.get(B)
        assert entry is not None
        self.assertEqual(entry.good, advance(None, ok, NOW - CACHE_TTL_SECONDS).good)
        self.assertEqual(entry.failures, 2)

    def test_account_without_backup_is_flagged_not_probed(self) -> None:
        del self.keychain.items[("gemini-agy-backup", B)]
        cache = self._refresh()
        self.assertEqual(self._status(cache, B), ("no_keychain", 0))
        self.assertEqual(set(self.probed), {A, C})

    def test_works_even_when_cli_slot_is_signed_out(self) -> None:
        with self.store.locked():
            self.store.clear_slot()
        cache = self._refresh([A, B])
        self.assertEqual([self._status(cache, e) for e in (A, B)], [("ok", 0), ("ok", 0)])
        self.assertIsNone(self.store.slot_raw())

    def test_accounts_no_longer_configured_are_dropped(self) -> None:
        self._seed_cache(gone=(account_probe.quota_from_result(GOOD), NOW))
        self._refresh()
        self.assertIsNone(UsageCache.load(self.cache_path).get("gone@x.com"))

    def test_unwritable_cache_does_not_stop_the_refresh(self) -> None:
        shutil.rmtree(self.cache_path.parent)
        self.cache_path.parent.write_text("a file where the directory should be", encoding="utf-8")
        cache = self._refresh()
        self.assertEqual([self._status(cache, e) for e in ACCOUNTS], [("ok", 0)] * 3)

    def test_every_outcome_another_cache_version_wrote_is_probed_once(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        ok = account_probe.quota_from_result(GOOD)
        cached = {
            A: {
                "at": NOW - 5,
                "result": AccountQuota("auth_failed", message="invalid_client").to_json(),
                "failures": 3,
            },
            B: {"at": NOW - 5, "result": AccountQuota("ineligible").to_json()},
            C: {
                "at": NOW - 5,
                "result": AccountQuota("ok", ok.buckets, ok.members, tier_id="pro").to_json(),
            },
        }
        self.cache_path.write_text(json.dumps({"version": 2, "accounts": cached}), encoding="utf-8")
        self._refresh()
        self.assertEqual(set(self.probed), {A, B, C})

        self.calls.clear()
        self.now += 10
        cache = self._refresh()
        self.assertEqual(self.probed, [])
        self.assertEqual(self._status(cache, A), ("ok", 0))

    def test_single_account_refresh_preserves_other_cached_accounts_and_models(self) -> None:
        self._refresh()
        self.now += 10
        cache = refresh.refresh_stale(
            self.store,
            [B],
            retain_accounts=[A, B, C],
            force=True,
            cache_path=self.cache_path,
            catalog_path=self.catalog_path,
            warmup_path=self.warmup_path,
            clock=lambda: self.now,
        )
        for email in (A, B, C):
            self.assertIsNotNone(cache.get(email))

    def test_ineligible_quota_preserves_google_verification_url(self) -> None:
        url = "https://accounts.google.com/v3/signin/continue?plt=abc&authuser"
        res = AgyResult(
            outcome="exited",
            code=1,
            stdout="",
            stderr=(
                "Eligibility check failed: Your current account is not eligible for Antigravity. "
                f"Verify your account to continue.\n{url}\n"
            ),
        )
        quota = account_probe.quota_from_result(res)
        self.assertEqual(quota.status, "ineligible")
        self.assertEqual(quota.message, url)

    def test_without_models_no_list_is_asked_for_even_when_missing(self) -> None:
        self._seed_catalog()
        self._refresh(with_models=False)
        self.assertEqual((set(self.probed), self.listed), (set(ACCOUNTS), []))

    def test_an_answer_another_process_saved_meanwhile_leaves_the_cache_alone(self) -> None:
        ok = account_probe.quota_from_result(GOOD)
        self._seed_cache(b=(ok, NOW - CACHE_TTL_SECONDS))
        progress: list[Progress] = []
        with mock.patch.object(refresh, "probe_account", return_value=None):
            cache = self._refresh([B], on_progress=progress.append)
        entry = cache.get(B)
        assert entry is not None
        self.assertEqual(entry.latest.at, NOW - CACHE_TTL_SECONDS)
        self.assertEqual(progress, [Progress(1, 1, B, False)])

    def test_an_account_whose_home_cannot_be_used_does_not_end_the_refresh(self) -> None:
        busy = AccountError("别的工具占着", "lock timeout")
        self.script[B] = [busy, busy]
        cache = self._refresh()
        self.assertEqual(self._status(cache, A), ("ok", 0))
        self.assertEqual(self._status(cache, B), ("error", 2))
        entry = cache.get(B)
        assert entry is not None
        self.assertIn("别的工具占着（lock timeout）", entry.latest.quota.message)

    def test_abandoning_a_refresh_tells_the_running_probes_to_stop(self) -> None:
        def give_up(_progress: Progress) -> None:
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self._refresh(on_progress=give_up)
        flags = [flag for flag in self.cancels if flag is not None]
        self.assertTrue(flags)
        self.assertTrue(all(flag.is_set() for flag in flags))

    def test_a_caller_giving_up_abandons_the_running_probes(self) -> None:
        giving_up = threading.Event()
        stopped_by_refresh = threading.Event()

        def stuck(_home: object, _raw: str, *, cancel: threading.Event, **_kwargs: object) -> None:
            giving_up.set()
            if cancel.wait(5):
                stopped_by_refresh.set()
            raise ProbeCancelledError

        with (
            mock.patch.object(refresh, "probe_account", side_effect=stuck),
            self.assertRaises(ProbeCancelledError),
        ):
            self._refresh([B], cancel=giving_up)
        self.assertTrue(stopped_by_refresh.is_set())

    def test_a_probe_hears_when_it_has_to_wait_for_another_process(self) -> None:
        waited = mock.Mock()
        with mock.patch.object(refresh, "probe_account", return_value=None) as probe_fn:
            self._seed_cache(b=(account_probe.quota_from_result(GOOD), NOW - CACHE_TTL_SECONDS))
            self._refresh([B], on_wait=waited)
        self.assertIs(probe_fn.call_args.kwargs["on_wait"], waited)


def _unused_usage(*families: str) -> str:
    """REAL_USAGE with the named families' weekly windows unused (no reset, 100% left)."""
    report = json.loads(REAL_USAGE)
    for group in report["command"]["data"]["groups"]:
        family = "gemini" if "gemini" in group["name"].lower() else "claude"
        if family not in families:
            continue
        for bucket in group["buckets"]:
            if bucket.get("window") == "weekly":
                bucket["remaining_fraction"] = 1
                bucket["reset_time"] = ""
    return json.dumps(report)


class WarmupRefreshTest(RefreshHarness):
    def setUp(self) -> None:
        super().setUp()
        self.run_agy = mock.Mock(return_value=AgyResult(0, "ok", ""))
        self.query_usage = mock.Mock(return_value=GOOD)
        for patcher in (
            mock.patch.object(probe, "run_agy", self.run_agy),
            mock.patch.object(probe, "query_usage", self.query_usage),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_fresh_cache_with_an_unused_family_is_warmed(self) -> None:
        active = account_probe.quota_from_result(GOOD)
        unused_answer = AgyResult(0, _unused_usage("claude"), "")
        unused = account_probe.quota_from_result(unused_answer)
        self._seed_cache(a=(unused, NOW - 5), b=(active, NOW - 5), c=(active, NOW - 5))
        self.script[A] = [unused_answer]
        cache = self._refresh()
        self.assertEqual(self.probed, [A])
        self.run_agy.assert_called_once()
        args = self.run_agy.call_args.args
        self.assertEqual(args[1][1], "claude-sonnet-4-6")
        self.query_usage.assert_called_once()
        self.assertEqual(self._status(cache, A), ("ok", 0))

    def test_each_warmup_start_is_announced_once_per_family(self) -> None:
        active = account_probe.quota_from_result(GOOD)
        unused_answer = AgyResult(0, _unused_usage("gemini", "claude"), "")
        unused = account_probe.quota_from_result(unused_answer)
        self._seed_cache(a=(unused, NOW - 5), b=(active, NOW - 5), c=(active, NOW - 5))
        self.script[A] = [unused_answer]
        started: list[str] = []
        self._refresh(on_warmup=started.append)
        self.assertEqual(started, [A, A])
        self.assertEqual(self.run_agy.call_count, 2)

    def test_with_warmup_false_leaves_unused_windows_alone(self) -> None:
        active = account_probe.quota_from_result(GOOD)
        unused_answer = AgyResult(0, _unused_usage("gemini", "claude"), "")
        unused = account_probe.quota_from_result(unused_answer)
        self._seed_cache(a=(unused, NOW - 5), b=(active, NOW - 5), c=(active, NOW - 5))
        self._refresh(with_warmup=False)
        self.assertEqual(self.probed, [])
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()

    def test_missing_models_are_fetched_and_used_in_the_same_round(self) -> None:
        active = account_probe.quota_from_result(GOOD)
        unused_answer = AgyResult(0, _unused_usage("gemini", "claude"), "")
        unused = account_probe.quota_from_result(unused_answer)
        self._seed_cache(a=(unused, NOW - 5), b=(active, NOW - 5), c=(active, NOW - 5))
        self._seed_catalog(B, C)
        self.script[A] = [unused_answer]
        self._refresh()
        self.assertEqual((self.probed, self.listed), ([A], [A]))
        models = [call.args[1][1] for call in self.run_agy.call_args_list]
        self.assertEqual(models, ["gemini-3.8-flash-high", "claude-sonnet-4-6"])
        self.query_usage.assert_called_once()

    def test_without_a_model_fetch_a_cached_list_still_warms(self) -> None:
        active = account_probe.quota_from_result(GOOD)
        unused_answer = AgyResult(0, _unused_usage("gemini", "claude"), "")
        unused = account_probe.quota_from_result(unused_answer)
        self._seed_cache(a=(unused, NOW - 5), b=(active, NOW - 5), c=(active, NOW - 5))
        self.script[A] = [unused_answer]
        self._refresh(with_models=False)
        self.assertEqual((self.probed, self.listed), ([A], []))
        models = [call.args[1][1] for call in self.run_agy.call_args_list]
        self.assertEqual(models, ["gemini-3.8-flash-high", "claude-sonnet-4-6"])
        self.query_usage.assert_called_once()

    def test_a_failed_model_fetch_falls_back_to_the_cached_list(self) -> None:
        active = account_probe.quota_from_result(GOOD)
        unused_answer = AgyResult(0, _unused_usage("gemini", "claude"), "")
        unused = account_probe.quota_from_result(unused_answer)
        self._seed_cache(a=(unused, NOW - 5), b=(active, NOW - 5), c=(active, NOW - 5))
        self._seed_catalog(B, C)
        catalog = ModelCatalog.load(self.catalog_path)
        catalog.record(A, STANDARD_MODELS, NOW - CATALOG_TTL_SECONDS)
        catalog.save()
        self.script[A] = [unused_answer]
        self.models_script[A] = [AgyResult(1, "", "boom")]
        self._refresh()
        self.assertEqual((self.probed, self.listed), ([A], [A]))
        models = [call.args[1][1] for call in self.run_agy.call_args_list]
        self.assertEqual(models, ["gemini-3.8-flash-high", "claude-sonnet-4-6"])
        self.query_usage.assert_called_once()

    def test_a_warmup_that_did_not_start_the_window_waits_for_its_cooldown(self) -> None:
        active = account_probe.quota_from_result(GOOD)
        unused_answer = AgyResult(0, _unused_usage("claude"), "")
        unused = account_probe.quota_from_result(unused_answer)
        self._seed_cache(a=(unused, NOW - 5), b=(active, NOW - 5), c=(active, NOW - 5))
        self.script[A] = [unused_answer]
        self.query_usage.return_value = unused_answer
        self._refresh()
        self.run_agy.assert_called_once()

        self.now = NOW + 10
        self._refresh()
        self.run_agy.assert_called_once()

        self.now = NOW + COOLDOWN_SECONDS
        self.script[A] = [unused_answer]
        self._refresh()
        self.assertEqual(self.run_agy.call_count, 2)


if __name__ == "__main__":
    unittest.main()
