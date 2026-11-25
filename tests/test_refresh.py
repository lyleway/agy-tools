"""refresh_stale: which accounts get probed, retries, persistence and slot safety."""

from __future__ import annotations

import json
import shutil
import signal
import threading
import unittest
from unittest import mock

from agylib import refresh
from agylib.accounts import AccountError, AccountStore
from agylib.backoff import RETRY_AFTER_SECONDS
from agylib.probe import AbortCheck, AgyResult
from agylib.quota import AccountQuota
from agylib.refresh import Progress, RefreshYieldedError
from agylib.usage_cache import (
    CACHE_TTL_SECONDS,
    REFUSAL_TTL_SECONDS,
    UsageCache,
    advance,
)
from tests.probe_results import GOOD, LOCATION_REFUSAL, LOGIN_PROMPT, TIMED_OUT
from tests.refresh_harness import NOW, A, B, C, RefreshHarness
from tests.support import ACCOUNTS, FakeKeychain, make_token


class RefreshTest(RefreshHarness):
    def test_probes_each_account_with_its_token_and_restores_the_slot(self) -> None:
        progress: list[Progress] = []
        self._refresh(on_progress=progress.append)
        self.assertEqual(self.probed, ACCOUNTS)
        # The live account is probed with the live token, the others with their backups.
        self.assertEqual(self.calls[0][1], self.live_raw)
        self.assertEqual(self.calls[1][1], make_token(B, access="backup"))
        self.assertEqual(self.store.slot_raw(), self.live_raw)
        self.assertEqual(
            progress, [Progress(1, 3, A, False), Progress(2, 3, B, False), Progress(3, 3, C, False)]
        )

    def test_answers_are_returned_and_persisted(self) -> None:
        cache = self._refresh()
        for email in ACCOUNTS:
            self.assertEqual(self._status(cache, email), ("ok", 0))
            self.assertEqual(UsageCache.load(self.cache_path).get(email), cache.get(email))

    def test_only_stale_accounts_are_probed(self) -> None:
        ok = refresh.quota_from_result(GOOD)
        self._seed_cache(
            a=(ok, NOW - 10),
            b=(ok, NOW - CACHE_TTL_SECONDS),
            c=(AccountQuota("timeout"), NOW - RETRY_AFTER_SECONDS),
        )
        progress: list[Progress] = []
        self._refresh(on_progress=progress.append)
        self.assertEqual(self.probed, [B, C])
        self.assertEqual([p.total for p in progress], [2, 2])

    def test_force_reprobes_fresh_accounts_but_not_what_finished_after_the_request(self) -> None:
        ok = refresh.quota_from_result(GOOD)
        self._seed_cache(a=(ok, NOW - 5), b=(ok, NOW - 5), c=(ok, NOW - 5))
        self._refresh(force=True)
        self.assertEqual(self.probed, ACCOUNTS)
        # A run that asked before those probes finished is answered by them.
        self.calls.clear()
        self.now = NOW + 100
        self._refresh(force=True, requested_at=NOW - 1)
        self.assertEqual(self.probed, [])

    def test_nothing_stale_means_no_slot_access(self) -> None:
        ok = refresh.quota_from_result(GOOD)
        self._seed_cache(a=(ok, NOW - 5), b=(ok, NOW - 5), c=(ok, NOW - 5))
        self._refresh()
        self.assertEqual((self.calls, self.keychain.writes), ([], []))

    def test_work_done_by_another_process_while_waiting_for_the_lock_is_not_repeated(self) -> None:
        other = AccountStore(self.keychain, self.lock_path)
        waiting = threading.Event()
        errors: list[BaseException] = []

        def waiting_refresh() -> None:
            try:
                self._refresh(on_wait=waiting.set)
            except BaseException as exc:  # a thread would otherwise swallow the failure
                errors.append(exc)

        worker = threading.Thread(target=waiting_refresh)
        with other.locked():
            worker.start()
            self.assertTrue(waiting.wait(5), "the refresh never found the lock taken")
            # The lock holder refreshes everything the waiting run asked for, then lets go.
            self.now = NOW + 2
            done = UsageCache(path=self.cache_path)
            for email in ACCOUNTS:
                done.record(email, refresh.quota_from_result(GOOD), NOW + 1)
            done.save()
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual((errors, self.calls), ([], []))

    def test_failed_probe_is_retried_once_after_the_pass_when_others_succeeded(self) -> None:
        self.script[B] = [LOGIN_PROMPT, GOOD]
        progress: list[Progress] = []
        cache = self._refresh(on_progress=progress.append)
        self.assertEqual(self.probed, [A, B, C, B])
        self.assertEqual(self.calls[3][1], make_token(B, access="backup"))
        self.assertEqual(progress[-1], Progress(1, 1, B, True))
        self.assertEqual(self._status(cache, B), ("ok", 0))
        self.assertEqual(self.store.slot_raw(), self.live_raw)

    def test_failing_again_on_retry_counts_as_a_repeated_failure(self) -> None:
        self.script[B] = [LOGIN_PROMPT, TIMED_OUT, GOOD]
        cache = self._refresh()
        self.assertEqual(self.probed, [A, B, C, B])
        self.assertEqual(self._status(cache, B), ("timeout", 2))

    def test_only_failed_accounts_are_retried_and_only_once(self) -> None:
        self.script[A] = [TIMED_OUT, TIMED_OUT, TIMED_OUT]
        self.script[C] = [LOGIN_PROMPT, LOGIN_PROMPT, LOGIN_PROMPT]
        self._refresh()
        self.assertEqual(self.probed, [A, B, C, A, C])

    def test_no_retry_when_every_probe_failed(self) -> None:
        for email in ACCOUNTS:
            self.script[email] = [TIMED_OUT, GOOD]
        cache = self._refresh()
        self.assertEqual(self.probed, ACCOUNTS)
        self.assertEqual([self._status(cache, e) for e in ACCOUNTS], [("timeout", 1)] * 3)

    def test_a_refused_location_still_proves_the_network_reaches_google(self) -> None:
        self.script[A] = [LOCATION_REFUSAL]
        self.script[B] = [TIMED_OUT, GOOD]
        self.script[C] = [TIMED_OUT, GOOD]
        cache = self._refresh()
        self.assertEqual(self.probed, [A, B, C, B, C])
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
        self.assertEqual(self.probed, ACCOUNTS)
        self.assertEqual(self._status(cache, B), ("ineligible", 0))

    def test_a_refused_location_is_final_too(self) -> None:
        self.script[B] = [LOCATION_REFUSAL, GOOD]
        cache = self._refresh()
        self.assertEqual(self.probed, ACCOUNTS)
        self.assertEqual(self._status(cache, B), ("unsupported_region", 0))

    def test_a_refused_account_is_asked_again_only_after_a_day_or_when_forced(self) -> None:
        self.script[B] = [LOCATION_REFUSAL] * 3
        self._refresh()
        self.assertEqual(self.probed, ACCOUNTS)

        # Past the quota TTL only the accounts with quota are due again.
        self.calls.clear()
        self.now = NOW + CACHE_TTL_SECONDS + 1
        self._refresh()
        self.assertEqual(self.probed, [A, C])

        self.calls.clear()
        self.now = NOW + REFUSAL_TTL_SECONDS + 1
        self._refresh()
        self.assertEqual(self.probed, ACCOUNTS)

        # A forced refresh does not wait for the day to pass.
        self.calls.clear()
        self.now += 1
        self._refresh(force=True)
        self.assertEqual(self.probed, ACCOUNTS)

    def test_each_answer_is_saved_as_it_arrives(self) -> None:
        self.script[B] = [KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            self._refresh()
        saved = UsageCache.load(self.cache_path)
        self.assertEqual([saved.get(email) is not None for email in ACCOUNTS], [True, False, False])
        self.assertEqual(self.store.slot_raw(), self.live_raw)

    def test_a_failed_probe_does_not_discard_older_data(self) -> None:
        ok = refresh.quota_from_result(GOOD)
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
        self.assertEqual(self.probed, [A, C])

    def test_untouched_slot_is_not_rewritten(self) -> None:
        del self.keychain.items[("gemini-agy-backup", B)]
        self._refresh([B])
        self.assertEqual(self.keychain.writes, [])

    def test_signed_out_slot_raises_an_error_that_says_so_in_plain_words(self) -> None:
        del self.keychain.items[("gemini", "antigravity")]
        with self.assertRaises(AccountError) as caught:
            self._refresh()
        self.assertIn("没有登录", str(caught.exception))

    def test_holds_the_slot_lock_while_probing(self) -> None:
        other = AccountStore(self.keychain, self.lock_path)
        refused: list[bool] = []

        def query(abort: AbortCheck | None = None) -> AgyResult:
            try:
                with other.locked(timeout=0.2):
                    refused.append(False)
            except AccountError:
                refused.append(True)
            return GOOD

        with mock.patch.object(refresh, "query_usage", side_effect=query):
            refresh.refresh_stale(
                self.store, [A], cache_path=self.cache_path, catalog_path=self.catalog_path
            )
        self.assertEqual(refused, [True])

    def test_only_a_background_run_can_be_told_to_stop(self) -> None:
        offered: list[AbortCheck | None] = []

        def query(abort: AbortCheck | None = None) -> AgyResult:
            offered.append(abort)
            return GOOD

        for background in (False, True):
            with mock.patch.object(refresh, "query_usage", side_effect=query):
                refresh.refresh_stale(
                    self.store,
                    [A],
                    force=True,
                    background=background,
                    cache_path=self.cache_path,
                    catalog_path=self.catalog_path,
                    clock=lambda: self.now,
                )
            self.now += 1
        self.assertIsNone(offered[0])
        self.assertTrue(callable(offered[1]))

    def test_background_run_steps_aside_for_a_session_waiting_for_the_slot(self) -> None:
        other = AccountStore(self.keychain, self.lock_path)
        queued, got_lock = threading.Event(), threading.Event()

        def session_start() -> None:
            with other.locked(timeout=10, on_wait=queued.set):
                got_lock.set()

        starter = threading.Thread(target=session_start)

        def query(abort: AbortCheck | None = None) -> AgyResult:
            assert abort is not None
            starter.start()
            self.assertTrue(queued.wait(5), "the session never queued for the slot")
            self.assertTrue(abort())
            return AgyResult(-1, "", "", "yielded")

        with (
            mock.patch.object(refresh, "query_usage", side_effect=query),
            self.assertRaises(RefreshYieldedError),
        ):
            refresh.refresh_stale(
                self.store,
                [B, C],
                background=True,
                cache_path=self.cache_path,
                catalog_path=self.catalog_path,
            )
        self.assertTrue(got_lock.wait(5))
        starter.join(5)
        self.assertEqual(self.store.slot_raw(), self.live_raw)
        # A probe that was cut short says nothing about the account.
        self.assertIsNone(UsageCache.load(self.cache_path).get(B))

    def test_accounts_no_longer_configured_are_dropped(self) -> None:
        self._seed_cache(gone=(refresh.quota_from_result(GOOD), NOW))
        self._refresh()
        self.assertIsNone(UsageCache.load(self.cache_path).get("gone@x.com"))

    def test_unwritable_cache_does_not_stop_the_refresh(self) -> None:
        shutil.rmtree(self.cache_path.parent)
        self.cache_path.parent.write_text("a file where the directory should be", encoding="utf-8")
        cache = self._refresh()
        self.assertEqual([self._status(cache, e) for e in ACCOUNTS], [("ok", 0)] * 3)

    def test_termination_signals_raise_during_probing_and_are_restored_after(self) -> None:
        from agylib import _platform

        before = {sig: signal.getsignal(sig) for sig in _platform.termination_signals()}
        during: dict[str, object] = {}

        def query(abort: AbortCheck | None = None) -> AgyResult:
            during.update({sig.name: signal.getsignal(sig) for sig in before})
            return GOOD

        with mock.patch.object(refresh, "query_usage", side_effect=query):
            refresh.refresh_stale(
                self.store, [A], cache_path=self.cache_path, catalog_path=self.catalog_path
            )
        for sig, handler in before.items():
            self.assertNotEqual(during[sig.name], handler)
            self.assertTrue(callable(during[sig.name]))
            self.assertEqual(signal.getsignal(sig), handler)

    def test_handlers_are_restored_after_a_failure_too(self) -> None:
        before = signal.getsignal(signal.SIGTERM)
        self.script[A] = [RuntimeError("boom")]
        with self.assertRaises(RuntimeError):
            self._refresh()
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)

    def test_probe_token_reports_slot_write_failures(self) -> None:
        store = AccountStore(FakeKeychain(corrupt_writes=True), self.tmp / "other.lock")
        with store.locked():
            quota = refresh.probe_token(store, "tok")
        self.assertEqual(quota.status, "error")
        self.assertIn("the slot differs", quota.message)  # the cause, for whoever reads the table

    def test_probe_token_without_credentials_does_not_run_agy(self) -> None:
        with mock.patch.object(refresh, "query_usage") as query, self.store.locked():
            self.assertEqual(refresh.probe_token(self.store, None).status, "no_keychain")
        query.assert_not_called()

    def test_legacy_cache_without_tier_triggers_one_refresh_for_ok_accounts(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        ok_no_tier = refresh.quota_from_result(GOOD).to_json()
        refused = AccountQuota("unsupported_region").to_json()
        self.cache_path.write_text(
            json.dumps(
                {
                    "accounts": {
                        A: {"at": NOW - 5, "result": ok_no_tier},
                        B: {"at": NOW - 5, "result": refused},
                        C: {"at": NOW - 5, "result": ok_no_tier},
                    }
                }
            ),
            encoding="utf-8",
        )
        self._refresh()
        self.assertEqual(self.probed, [A, C])

        # Once refreshed under v2, a second non-forced run trusts the cache.
        self.calls.clear()
        self.now += 10
        self._refresh()
        self.assertEqual(self.probed, [])

    def test_single_account_refresh_preserves_other_cached_accounts_and_models(self) -> None:
        self._refresh()
        self.now += 10

        with mock.patch.object(refresh, "query_usage", return_value=GOOD) as query:
            cache = refresh.refresh_stale(
                self.store,
                [B],
                retain_accounts=[A, B, C],
                force=True,
                cache_path=self.cache_path,
                catalog_path=self.catalog_path,
                clock=lambda: self.now,
            )
        self.assertEqual(query.call_count, 1)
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
        quota = refresh.quota_from_result(res)
        self.assertEqual(quota.status, "ineligible")
        self.assertEqual(quota.message, url)


if __name__ == "__main__":
    unittest.main()
