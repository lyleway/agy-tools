from __future__ import annotations

import tempfile
import threading
import time
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from agylib import refresh, selection
from agylib.accounts import AccountStore
from agylib.probe import AgyResult
from agylib.quota import AccountQuota, Bucket, Status
from agylib.selection import Choice, Family, Shortfall, UnjudgedAccountsError, pick_account
from agylib.usage_cache import CACHE_TTL_SECONDS, UsageCache, advance
from tests.probe_results import LOCATION_REFUSAL, LOGIN_PROMPT, REAL_USAGE, TIMED_OUT
from tests.quota_figures import ok, with_resets
from tests.refresh_harness import NOW, A, B, C, RefreshHarness
from tests.support import ACCOUNTS, FakeKeychain

ROSTER = ["a", "b", "c", "d", "cur"]


class PickTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = AccountStore(FakeKeychain(), Path(self._tmp.name) / "slot.lock")
        self.cancel = threading.Event()
        self.asked: list[str] = []
        self.ask_options: list[dict[str, object]] = []

    def _pick(
        self,
        answers: dict[str, AccountQuota],
        cached: dict[str, AccountQuota] | UsageCache,
        family: Family | None = "gemini",
        weights: dict[str, int] | None = None,
    ) -> Choice | Shortfall:
        """Pick among `answers`' accounts; `answers` is what agy says when asked about each."""

        def ask(_store: AccountStore, accounts: list[str], **options: object) -> UsageCache:
            (email,) = accounts
            self.asked.append(email)
            self.ask_options.append(options)
            # Like the real refresh, the answer is added to what the cache knew of the account.
            before = known.get(email)
            answered = UsageCache({email: before} if before else {})
            answered.record(email, answers[email], selection.time.time())
            return answered

        known = (
            cached
            if isinstance(cached, UsageCache)
            else UsageCache({email: advance(None, quota, 0.0) for email, quota in cached.items()})
        )
        with (
            mock.patch.object(selection, "refresh_stale", side_effect=ask),
            mock.patch.object(selection, "load_accounts", return_value=ROSTER),
            mock.patch.object(selection, "load_weights", return_value=weights or {}),
            mock.patch.object(UsageCache, "load", return_value=known),
        ):
            return pick_account(self.store, [*answers, "cur"], "cur", family, self.cancel)

    def test_stops_at_the_first_good_account_in_cache_order(self) -> None:
        answers = {"a": ok(gw=90), "b": ok(gw=90), "c": ok(gw=90)}
        cached = {"a": ok(gw=10), "b": ok(gw=80), "c": ok(gw=99)}
        self.assertEqual(self._pick(answers, cached), Choice("c", 90))
        self.assertEqual(self.asked, ["c"])

    def test_an_account_about_to_reset_is_picked_before_one_with_more_quota(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(40, 1.0)),
            "b": with_resets(NOW, gw=(90, 72.0)),
        }
        answers = {"a": ok(gw=40), "b": ok(gw=90)}
        with mock.patch.object(selection, "time") as clock:
            clock.time.return_value = NOW
            self.assertEqual(self._pick(answers, cached), Choice("a", 40))
        self.assertEqual(self.asked, ["a"])

    def test_a_window_whose_reset_passed_is_full_when_ranking_and_judging_quota(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(50, 0.6), g5=(0, -0.25)),
            "b": with_resets(NOW, gw=(90, 72.0), g5=(100, 4.0)),
        }
        answers = {"a": ok(gw=50, g5=100), "b": ok(gw=90, g5=100)}
        with mock.patch.object(selection, "time") as clock:
            clock.time.return_value = NOW
            self.assertEqual(self._pick(answers, cached), Choice("a", 50))
        self.assertEqual(self.asked, ["a"])

    def test_a_last_good_report_with_a_window_that_has_reset_counts_it_as_full(self) -> None:
        known = UsageCache(
            {
                "a": advance(
                    advance(None, with_resets(NOW, gw=(20, -1.0), g5=(80, 4.0)), 1.0),
                    AccountQuota("timeout"),
                    2.0,
                )
            }
        )
        with mock.patch.object(selection, "time") as clock:
            clock.time.return_value = NOW
            self.assertEqual(
                self._pick({"a": AccountQuota("timeout")}, known),
                Choice("a", 80, confirmed=False),
            )

    def test_the_account_weighed_more_is_taken_while_it_still_has_enough_quota(self) -> None:
        answers = {"a": ok(gw=90), "b": ok(gw=25)}
        self.assertEqual(self._pick(answers, answers, weights={"b": 80}), Choice("b", 25))
        self.assertEqual(self.asked, ["b"])

    def test_the_account_weighed_more_is_taken_even_when_nearly_empty(self) -> None:
        answers = {"a": ok(gw=90), "b": ok(gw=10)}
        self.assertEqual(self._pick(answers, answers, weights={"b": 80}), Choice("b", 10))
        self.assertEqual(self.asked, ["b"])

    def test_each_candidate_is_asked_alone_without_model_lists_and_keeping_the_roster(self) -> None:
        self._pick({"a": ok(gw=90)}, {})
        self.assertEqual(
            self.ask_options,
            [
                {
                    "retain_accounts": ROSTER,
                    "need_report": True,
                    "with_models": False,
                    "with_warmup": False,
                    "cancel": self.cancel,
                }
            ],
        )

    def test_stale_cache_is_corrected_by_asking_agy(self) -> None:
        answers = {"a": ok(gw=0), "b": ok(gw=70)}
        cached = {"a": ok(gw=100), "b": ok(gw=50)}
        self.assertEqual(self._pick(answers, cached), Choice("b", 70))
        self.assertEqual(self.asked, ["a", "b"])

    def test_a_failed_probe_does_not_hide_what_was_known_before(self) -> None:
        # a's latest probe failed but it was nearly full before, so it is still tried first.
        known = UsageCache(
            {
                "a": advance(advance(None, ok(gw=95), 1.0), AccountQuota("timeout"), 2.0),
                "b": advance(None, ok(gw=60), 2.0),
            }
        )
        answers = {"a": ok(gw=90), "b": ok(gw=60)}
        self.assertEqual(self._pick(answers, known), Choice("a", 90))
        self.assertEqual(self.asked, ["a"])

    def test_a_confirmed_account_is_preferred_to_one_that_could_not_be_asked(self) -> None:
        answers = {"a": AccountQuota("timeout"), "b": ok(gw=40)}
        cached = {"a": ok(gw=90), "b": ok(gw=50)}
        self.assertEqual(self._pick(answers, cached), Choice("b", 40))
        self.assertEqual(self.asked, ["a", "b"])

    def test_when_asking_fails_the_last_good_report_stands_in_and_says_so(self) -> None:
        answers = {"a": AccountQuota("timeout")}
        self.assertEqual(self._pick(answers, {"a": ok(gw=90)}), Choice("a", 90, confirmed=False))

    def test_a_confirmed_small_remainder_is_used_before_an_unconfirmed_one(self) -> None:
        answers = {"a": ok(gw=5), "b": AccountQuota("error")}
        cached = {"a": ok(gw=5), "b": ok(gw=80)}
        self.assertEqual(self._pick(answers, cached), Choice("a", 5))
        self.assertEqual(self.asked, ["b", "a"])

    def test_a_lost_login_is_not_made_up_for_by_an_old_report(self) -> None:
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick({"a": AccountQuota("auth_failed")}, {"a": ok(gw=90)})
        self.assertEqual(caught.exception.detail, "a: auth_failed")

    def test_an_old_report_of_nothing_left_does_not_stand_in_for_a_failed_look(self) -> None:
        # Its window may have reset since, so "short of quota" would be a guess.
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick({"a": AccountQuota("timeout")}, {"a": ok(gw=0)})
        self.assertEqual(caught.exception.detail, "a: timeout")

    def test_falls_back_to_the_best_account_with_any_quota(self) -> None:
        answers = {"a": ok(gw=5), "b": ok(gw=15), "c": ok(gw=0), "d": AccountQuota("error")}
        self.assertEqual(self._pick(answers, {}), Choice("b", 15))
        self.assertEqual(sorted(self.asked), ["a", "b", "c", "d"])

    def test_an_account_with_only_a_weekly_window_takes_over_by_what_that_window_has(self) -> None:
        weekly_only = AccountQuota("ok", {"gw": Bucket(98)})
        answers = {"a": ok(gw=10, g5=10), "b": weekly_only}
        self.assertEqual(self._pick(answers, {}), Choice("b", 98))
        # It lists nothing for Claude, so it has no Claude quota to take over with.
        shown = "a: Claude 每周 无数据, Claude 5小时 无数据"
        self.assertEqual(self._pick({"a": weekly_only}, {}, "claude"), Shortfall(shown))

    def test_no_account_has_quota_when_every_candidate_reported_none(self) -> None:
        answers = {"a": ok(gw=0, g5=40), "b": ok(gw=0, g5=0)}
        shown = "a: Gemini 每周 0%, Gemini 5小时 40%; b: Gemini 每周 0%, Gemini 5小时 0%"
        self.assertEqual(self._pick(answers, {}), Shortfall(shown))

    def test_a_shortfall_shows_a_missing_figure_as_unknown_not_as_zero(self) -> None:
        # A trial plan reports no Claude rows: what it has there is not known, which is not 0%.
        trial = AccountQuota(
            "ok", {"gw": Bucket(0), "g5": Bucket(100), "cw": Bucket(-1), "c5": Bucket(-1)}
        )
        shown = "a: Claude 每周 无数据, Claude 5小时 无数据"
        self.assertEqual(self._pick({"a": trial}, {}, "claude"), Shortfall(shown))
        sparse = AccountQuota("ok", {"gw": Bucket(0)})
        shown = "a: Gemini 每周 0%, Gemini 5小时 无数据"
        self.assertEqual(self._pick({"a": sparse}, {}, "gemini"), Shortfall(shown))

    def test_a_shortfall_of_an_unfamiliar_model_shows_all_four_buckets(self) -> None:
        shown = "a: Gemini 每周 0%, Gemini 5小时 100%, Claude 每周 100%, Claude 5小时 100%"
        self.assertEqual(self._pick({"a": ok(gw=0)}, {}, None), Shortfall(shown))

    def test_candidates_that_could_not_be_judged_are_not_called_short_of_quota(self) -> None:
        answers = {"a": ok(gw=0), "b": AccountQuota("ineligible"), "c": AccountQuota("timeout")}
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick(answers, {})
        self.assertIn("没能确认", str(caught.exception))
        self.assertEqual(caught.exception.detail, "b: ineligible; c: timeout")

    def test_an_account_with_any_quota_is_taken_over_unjudged_ones(self) -> None:
        answers = {"a": AccountQuota("timeout"), "b": ok(gw=5)}
        self.assertEqual(self._pick(answers, {}), Choice("b", 5))

    def test_an_account_the_cache_knows_to_be_refused_is_asked_again(self) -> None:
        answers = {"a": ok(gw=0), "b": ok(gw=90)}
        refusals: tuple[Status, ...] = ("ineligible", "unsupported_region")
        for refusal in refusals:
            with self.subTest(refusal):
                self.asked.clear()
                cached = {"a": ok(gw=50), "b": AccountQuota(refusal)}
                self.assertEqual(self._pick(answers, cached), Choice("b", 90))
                self.assertEqual(self.asked, ["a", "b"])

    def test_family_is_respected(self) -> None:
        answers = {"a": ok(gw=0, cw=90)}
        shown = "a: Gemini 每周 0%, Gemini 5小时 100%"
        self.assertEqual(self._pick(answers, {}, "gemini"), Shortfall(shown))
        self.assertEqual(self._pick(answers, {}, "claude"), Choice("a", 90))

    def test_a_stale_cached_low_choice_is_force_probed_and_confirmed(self) -> None:
        cached_entry = advance(None, ok(gw=15), time.time() - 60.0)
        cache = UsageCache({"b": cached_entry})
        calls: list[dict[str, object]] = []

        def refresh(_store: AccountStore, accounts: list[str], **options: object) -> UsageCache:
            calls.append(options)
            entry = advance(None, ok(gw=18), time.time()) if options.get("force") else cached_entry
            return UsageCache({"b": entry})

        with (
            mock.patch.object(selection, "refresh_stale", side_effect=refresh),
            mock.patch.object(selection, "load_accounts", return_value=["b"]),
            mock.patch.object(selection, "load_weights", return_value={}),
            mock.patch.object(UsageCache, "load", return_value=cache),
        ):
            choice = pick_account(self.store, ["b"], "cur", "gemini", self.cancel)
        self.assertEqual(choice, Choice("b", 18))
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[1].get("force"))

    def test_a_low_report_with_a_future_timestamp_is_never_trusted(self) -> None:
        future_entry = advance(None, ok(gw=10), time.time() + 3600.0)
        cache = UsageCache({"b": future_entry})
        with (
            mock.patch.object(selection, "refresh_stale", return_value=cache),
            mock.patch.object(selection, "load_accounts", return_value=["b"]),
            mock.patch.object(selection, "load_weights", return_value={}),
            mock.patch.object(UsageCache, "load", return_value=cache),
            self.assertRaises(UnjudgedAccountsError) as caught,
        ):
            pick_account(self.store, ["b"], "cur", "gemini", self.cancel)
        self.assertIn("时间异常", caught.exception.detail)


class PickWithRefreshTest(RefreshHarness):
    """`pick_account` on the real refresh: only a recent quota report is not asked again."""

    def _pick(
        self, accounts: list[str], weights: dict[str, int] | None = None
    ) -> Choice | Shortfall:
        original_load = UsageCache.load
        asked = partial(
            refresh.refresh_stale,
            cache_path=self.cache_path,
            catalog_path=self.catalog_path,
            warmup_path=self.warmup_path,
            home_root=self.home_root,
            clock=lambda: self.now,
        )
        with (
            mock.patch.object(selection, "refresh_stale", asked),
            mock.patch.object(selection, "load_accounts", return_value=ACCOUNTS),
            mock.patch.object(selection, "load_weights", return_value=weights or {}),
            mock.patch.object(
                UsageCache, "load", side_effect=lambda _path=None: original_load(self.cache_path)
            ),
            mock.patch.object(selection, "time") as clock,
        ):
            clock.time.return_value = self.now
            return pick_account(self.store, accounts, A, "gemini", threading.Event())

    def test_a_recent_answer_stands_without_asking_agy(self) -> None:
        self._seed_settled_quota(at=NOW - CACHE_TTL_SECONDS + 60)
        self.assertEqual(self._pick([B, C]), Choice(B, 30))
        self.assertEqual(self.probed, [])

    def test_a_recent_cache_with_a_reset_passed_is_full_without_asking_agy(self) -> None:
        self._seed_cache(b=(with_resets(NOW, gw=(50, 0.6), g5=(0, -0.25)), NOW - 5))
        self.assertEqual(self._pick([B]), Choice(B, 50))
        self.assertEqual(self.probed, [])

    def test_an_answer_past_its_lifetime_is_asked_for_again(self) -> None:
        self._seed_settled_quota(at=NOW - CACHE_TTL_SECONDS)
        self.script[B] = [AgyResult(0, REAL_USAGE.replace("0.30136486887931824", "0.9"), "")]
        self.assertEqual(self._pick([B, C]), Choice(B, 80))
        self.assertEqual(self.probed, [B])

    def test_picking_never_asks_for_a_model_list(self) -> None:
        self._seed_catalog()
        self._pick([B])
        self.assertEqual(self.listed, [])

    def test_a_recent_refusal_is_asked_again(self) -> None:
        # A refused location follows the network: it may have lifted since, and the session
        # must not stay on an empty account for a day because of an answer it cannot trust.
        self._seed_cache(b=(AccountQuota("unsupported_region"), NOW - 5))
        self.assertEqual(self._pick([B]), Choice(B, 30))
        self.assertEqual(self.probed, [B])

    def test_a_failure_still_inside_its_backoff_is_asked_again(self) -> None:
        self._seed_cache(b=(AccountQuota("timeout"), NOW - 5))
        self.assertEqual(self._pick([B]), Choice(B, 30))
        self.assertEqual(self.probed, [B])

    def _seed_failure_after_a_report(
        self, failure: AccountQuota, report: AccountQuota | None = None
    ) -> None:
        cache = UsageCache(path=self.cache_path)
        cache.record(B, report or ok(gw=30, g5=30), NOW - 2 * CACHE_TTL_SECONDS)
        cache.record(B, failure, NOW - 5)
        cache.save()

    def test_the_last_good_report_stands_in_when_asking_fails_again(self) -> None:
        self._seed_failure_after_a_report(AccountQuota("timeout"))
        self.script[B] = [TIMED_OUT, TIMED_OUT]
        self.assertEqual(self._pick([B]), Choice(B, 30, confirmed=False))
        self.assertEqual(self.probed, [B, B])  # a lone account is retried once

    def test_a_lost_login_is_not_made_up_for_by_an_old_report(self) -> None:
        self._seed_failure_after_a_report(AccountQuota("auth_failed"))
        self.script[B] = [LOGIN_PROMPT, LOGIN_PROMPT]
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick([B])
        self.assertEqual(caught.exception.detail, f"{B}: auth_failed")

    def test_an_old_report_of_nothing_left_is_not_made_up_for_either(self) -> None:
        self._seed_failure_after_a_report(AccountQuota("timeout"), ok(gw=0, g5=0))
        self.script[B] = [TIMED_OUT, TIMED_OUT]
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick([B])
        self.assertEqual(caught.exception.detail, f"{B}: timeout")

    def test_a_candidate_that_cannot_be_asked_is_reported_not_called_short_of_quota(self) -> None:
        self.script[B] = [TIMED_OUT, TIMED_OUT]
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick([B])
        self.assertEqual(caught.exception.detail, f"{B}: timeout")

    def test_a_candidate_refused_for_its_location_right_now_is_reported_too(self) -> None:
        self.script[B] = [LOCATION_REFUSAL]
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick([B])
        self.assertEqual(caught.exception.detail, f"{B}: unsupported_region")

    def test_candidates_that_reported_nothing_left_are_listed_with_what_agy_said(self) -> None:
        drained = AgyResult(0, REAL_USAGE.replace("0.30136486887931824", "0"), "")
        self.script[B] = [drained]
        self.script[C] = [drained]
        shown = "Gemini 每周 80%, Gemini 5小时 0%"
        self.assertEqual(self._pick([B, C]), Shortfall(f"{B}: {shown}; {C}: {shown}"))
        self.assertEqual(self.probed, [B, C])

    def test_cached_low_inside_ttl_is_force_probed_before_use(self) -> None:
        low = ok(gw=80, g5=15)
        self._seed_cache(b=(low, NOW - 60))
        self.script[B] = [AgyResult(0, REAL_USAGE.replace("0.30136486887931824", "0.12"), "")]
        self.assertEqual(self._pick([B]), Choice(B, 12))
        self.assertEqual(self.probed, [B])

    def test_a_cached_low_candidate_with_higher_weight_is_force_probed_and_chosen(self) -> None:
        self._seed_cache(b=(ok(gw=80, g5=15), NOW - 60), c=(ok(gw=80, g5=40), NOW - 60))
        self.assertEqual(self._pick([B, C], weights={B: 90}), Choice(B, 30))
        self.assertEqual(self.probed, [B])

    def test_a_failed_forced_low_probe_is_reported_not_taken_as_quota(self) -> None:
        self._seed_cache(b=(ok(gw=80, g5=15), NOW - 60))
        self.script[B] = [TIMED_OUT, TIMED_OUT]
        with self.assertRaises(UnjudgedAccountsError) as caught:
            self._pick([B])
        self.assertEqual(caught.exception.detail, f"{B}: timeout")
        self.assertEqual(self.probed, [B, B])

    def test_a_forced_low_probe_that_now_shows_nothing_is_a_shortfall(self) -> None:
        self._seed_cache(b=(ok(gw=80, g5=15), NOW - 60))
        self.script[B] = [AgyResult(0, REAL_USAGE.replace("0.30136486887931824", "0"), "")]
        self.assertEqual(self._pick([B]), Shortfall(f"{B}: Gemini 每周 80%, Gemini 5小时 0%"))
        self.assertEqual(self.probed, [B])


if __name__ == "__main__":
    unittest.main()
