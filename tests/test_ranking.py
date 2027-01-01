"""Which account automatic switching tries first: the quota figure and the order of candidates."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from agylib.account_probe import quota_from_result
from agylib.account_weights import DEFAULT_WEIGHT
from agylib.catalog import Model, ModelCatalog
from agylib.quota import AccountQuota, Bucket, Status
from agylib.ranking import family_model
from agylib.selection import (
    EXPIRING_WEEKLY_SECONDS,
    cross_family_models,
    earliest_window_reset,
    expiring_weekly_plan,
    expiring_weekly_targets,
    model_for_family,
    rank,
    score,
    weekly_reset_at,
)
from tests.probe_results import WEEKLY_ONLY
from tests.quota_figures import ok, with_resets

# Before the resets recorded in the fixtures, so their figures still stand as measured.
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()

UNUSABLE: tuple[Status, ...] = (
    "error",
    "no_keychain",
    "ineligible",
    "unsupported_region",
    "parse_err",
    "auth_failed",
    "timeout",
)


class ScoreTest(unittest.TestCase):
    def test_uses_the_tightest_bucket_of_the_family(self) -> None:
        quota = ok(gw=80, g5=35, cw=10, c5=90)
        self.assertEqual(score(quota, "gemini", NOW), 35)
        self.assertEqual(score(quota, "claude", NOW), 10)
        self.assertEqual(score(quota, None, NOW), 10)

    def test_a_bucket_whose_reset_has_passed_counts_as_full(self) -> None:
        quota = with_resets(NOW, gw=(50, 4.0), g5=(0, -0.1))
        self.assertEqual(score(quota, "gemini", NOW), 50)
        weekly = with_resets(NOW, gw=(0, -0.1), g5=(65, 4.0))
        self.assertEqual(score(weekly, "gemini", NOW), 65)

    def test_unusable_accounts_score_minus_one(self) -> None:
        for status in UNUSABLE:
            self.assertEqual(score(AccountQuota(status), "gemini", NOW), -1, status)

    def test_a_status_other_than_ok_never_counts_whatever_buckets_it_carries(self) -> None:
        # The cache file is external input: nothing stops an entry from pairing a
        # failed status with leftover healthy buckets.
        for status in UNUSABLE:
            self.assertEqual(score(AccountQuota(status, ok().buckets), "gemini", NOW), -1, status)

    def test_a_bucket_the_report_lacks_neither_limits_nor_disqualifies(self) -> None:
        # A plan may have no window of some kind (a weekly-only one has no 5-hour window), so a
        # bucket without a figure says nothing: it is not 0% either.
        partial = AccountQuota(
            "ok", {"gw": Bucket(90), "g5": Bucket(-1), "cw": Bucket(90), "c5": Bucket(90)}
        )
        self.assertEqual(score(partial, "gemini", NOW), 90)
        self.assertEqual(score(partial, "claude", NOW), 90)
        weekly_only = AccountQuota("ok", {"gw": Bucket(90)})
        self.assertEqual(score(weekly_only, "gemini", NOW), 90)
        self.assertEqual(score(weekly_only, None, NOW), 90)
        self.assertEqual(score(AccountQuota("ok", {"gw": Bucket(0)}), "gemini", NOW), 0)

    def test_a_family_the_report_has_no_figure_for_is_unknown(self) -> None:
        weekly_only = AccountQuota("ok", {"gw": Bucket(90)})
        self.assertEqual(score(weekly_only, "claude", NOW), -1)
        self.assertEqual(score(AccountQuota("ok"), "gemini", NOW), -1)
        unread = AccountQuota("ok", {"gw": Bucket(-1), "g5": Bucket(-1)})
        self.assertEqual(score(unread, "gemini", NOW), -1)
        self.assertEqual(score(unread, None, NOW), -1)

    def test_the_weekly_only_plan_agy_reports_is_judged_by_its_weekly_window(self) -> None:
        quota = quota_from_result(WEEKLY_ONLY)
        self.assertEqual(score(quota, "gemini", NOW), 98)
        self.assertEqual(score(quota, "claude", NOW), -1)
        self.assertEqual(score(quota, None, NOW), 98)


class RankTest(unittest.TestCase):
    def test_best_cached_first_current_excluded_ties_keep_file_order(self) -> None:
        cached = {
            "a": ok(gw=10),
            "b": ok(gw=90),
            "c": ok(gw=50),
            "d": ok(gw=50),
            "e": AccountQuota("error"),
        }
        order = rank(["a", "b", "c", "d", "e", "f"], "b", cached, "gemini", {}, now=NOW)
        self.assertEqual(order, ["c", "d", "a", "e", "f"])

    def test_family_decides_the_order(self) -> None:
        cached = {"a": ok(gw=10, cw=90), "b": ok(gw=90, cw=10)}
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["b", "a"])
        self.assertEqual(rank(["a", "b"], "x", cached, "claude", {}, now=NOW), ["a", "b"])

    def test_a_higher_weight_goes_first_whatever_the_quota(self) -> None:
        cached = {"a": ok(gw=90), "b": ok(gw=20), "c": ok(gw=60)}
        order = rank(["a", "b", "c"], "x", cached, "gemini", {"b": 80, "c": 20}, now=NOW)
        self.assertEqual(order, ["b", "a", "c"])

    def test_quota_only_orders_accounts_the_user_weighs_alike(self) -> None:
        cached = {"a": ok(gw=10), "b": ok(gw=90), "c": ok(gw=50)}
        # An account set to the default weight is the same as one never set; only c stands out.
        order = rank(
            ["a", "b", "c"], "x", cached, "gemini", {"a": DEFAULT_WEIGHT, "c": 51}, now=NOW
        )
        self.assertEqual(order, ["c", "b", "a"])

    def test_a_refused_account_goes_last_however_much_it_weighs(self) -> None:
        cached = {"a": ok(gw=10), "b": AccountQuota("ineligible")}
        self.assertEqual(rank(["b", "a"], "x", cached, "gemini", {"b": 100}, now=NOW), ["a", "b"])

    def test_an_account_known_to_be_refused_goes_last_not_away(self) -> None:
        cached = {
            "a": ok(gw=10),
            "b": AccountQuota("ineligible"),
            "c": AccountQuota("unsupported_region"),
            "d": AccountQuota("error"),
        }
        # Only a refusal of the account itself is lasting: a failed probe, a refused location
        # (it follows the network) and an uncached account are all unknown, in file order.
        order = rank(["a", "b", "c", "d", "e"], "x", cached, "gemini", {}, now=NOW)
        self.assertEqual(order, ["a", "c", "d", "e", "b"])


class ExpiringWeeklyTest(unittest.TestCase):
    def test_only_a_weekly_window_within_six_hours_and_earlier_is_a_target(self) -> None:
        cached = {
            "cur": with_resets(NOW, gw=(80, 24.0), g5=(100, 2.0)),
            "soon": with_resets(NOW, gw=(50, 1.0), g5=(100, 2.0)),
            "boundary": with_resets(NOW, gw=(50, EXPIRING_WEEKLY_SECONDS / 3600.0), g5=(100, 2.0)),
            "later": with_resets(NOW, gw=(50, 48.0), g5=(100, 2.0)),
            "low": with_resets(NOW, gw=(19, 1.0), g5=(100, 2.0)),
            "past": with_resets(NOW, gw=(50, -1.0), g5=(100, 2.0)),
            "missing": AccountQuota("ok", {"g5": Bucket(100)}),
            "error": AccountQuota("error", with_resets(NOW, gw=(50, 1.0)).buckets),
        }
        self.assertEqual(
            expiring_weekly_targets(
                ["cur", "boundary", "later", "low", "past", "missing", "error", "soon"],
                "cur",
                cached,
                "gemini",
                NOW,
            ),
            ["low", "soon"],
        )
        self.assertEqual(weekly_reset_at(cached["soon"], "gemini", NOW), NOW + 3600.0)
        self.assertIsNone(weekly_reset_at(cached["soon"], "claude", NOW))

    def test_a_current_account_that_already_resets_earlier_keeps_the_session(self) -> None:
        cached = {
            "cur": with_resets(NOW, gw=(80, 2.0), g5=(100, 1.0)),
            "earlier": with_resets(NOW, gw=(50, 0.5), g5=(100, 1.0)),
            "between": with_resets(NOW, gw=(50, 1.5), g5=(100, 1.0)),
            "later": with_resets(NOW, gw=(50, 3.0), g5=(100, 1.0)),
        }
        self.assertEqual(
            expiring_weekly_targets(
                ["later", "between", "earlier", "cur"], "cur", cached, "gemini", NOW
            ),
            ["between", "earlier"],
        )

    def test_an_unknown_current_deadline_or_family_moves_nothing(self) -> None:
        soon = with_resets(NOW, gw=(50, 1.0), g5=(100, 2.0))
        missing = AccountQuota("ok", {"g5": Bucket(100)})
        unreadable = AccountQuota("ok", {"gw": Bucket(80, "not a time"), "g5": Bucket(100)})
        for current in (missing, unreadable, AccountQuota("error", soon.buckets)):
            cached = {"cur": current, "soon": soon}
            self.assertEqual(expiring_weekly_targets(["soon"], "cur", cached, "gemini", NOW), [])
        known = {"cur": with_resets(NOW, gw=(80, 24.0), g5=(100, 2.0)), "soon": soon}
        self.assertEqual(expiring_weekly_targets(["soon"], "cur", known, None, NOW), [])
        self.assertEqual(expiring_weekly_targets(["soon"], "cur", known, "gemini", NOW), ["soon"])

    def test_an_expired_or_unused_new_cycle_current_account_is_safe_to_leave(self) -> None:
        soon = with_resets(NOW, gw=(50, 1.0), g5=(100, 2.0))
        for current in (
            with_resets(NOW, gw=(80, -1.0), g5=(100, 2.0)),
            AccountQuota("ok", {"gw": Bucket(100), "g5": Bucket(100)}),
        ):
            cached = {"cur": current, "soon": soon}
            self.assertEqual(
                expiring_weekly_targets(["soon"], "cur", cached, "gemini", NOW), ["soon"]
            )

    def test_the_family_chooses_which_weekly_window_is_compared(self) -> None:
        cached = {
            "cur": with_resets(NOW, gw=(80, 24.0), g5=(100, 2.0), cw=(80, 24.0), c5=(100, 2.0)),
            "soon-claude": with_resets(
                NOW, gw=(80, 48.0), g5=(100, 2.0), cw=(50, 1.0), c5=(100, 2.0)
            ),
        }
        self.assertEqual(expiring_weekly_targets(["soon-claude"], "cur", cached, "gemini", NOW), [])
        self.assertEqual(
            expiring_weekly_targets(["soon-claude"], "cur", cached, "claude", NOW),
            ["soon-claude"],
        )

    def test_all_expiring_targets_with_usable_quota_are_returned(self) -> None:
        cached = {
            "cur": with_resets(NOW, gw=(80, 24.0), g5=(100, 2.0)),
            "good": with_resets(NOW, gw=(50, 2.0), g5=(100, 2.0)),
            "tail": with_resets(NOW, gw=(12, 1.0), g5=(100, 2.0)),
            "tiny": with_resets(NOW, gw=(4, 0.5), g5=(100, 2.0)),
            "zero": with_resets(NOW, gw=(0, 0.5), g5=(100, 2.0)),
        }
        plan = expiring_weekly_plan(
            ["good", "tail", "tiny", "zero", "cur"], "cur", cached, "gemini", NOW
        )
        self.assertEqual(plan.targets, ("good", "tail", "tiny"))
        self.assertEqual(
            expiring_weekly_targets(["tail", "tiny", "cur"], "cur", cached, "gemini", NOW),
            ["tail", "tiny"],
        )

    def test_the_real_soon_resetting_weekly_budget_is_offered(self) -> None:
        cached = {
            "yululiu2018": with_resets(NOW, gw=(75, 19.0), g5=(24, 1.7)),
            "qyayun2023": with_resets(NOW, gw=(50, 0.6), g5=(0, -0.25)),
        }
        self.assertEqual(
            expiring_weekly_targets(
                ["yululiu2018", "qyayun2023"], "yululiu2018", cached, "gemini", NOW
            ),
            ["qyayun2023"],
        )


class ModelTargetTest(unittest.TestCase):
    NEON_XHIGH = Model("gemini-4-neon-xhigh", "Gemini 4 Neon (XHigh)")
    FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")
    SONNET = Model("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)")
    OPUS = Model("claude-opus-5-5-high", "Claude Opus 5.5 (High)")

    def _catalog(self) -> ModelCatalog:
        catalog = ModelCatalog()
        catalog.record("a@x.com", [self.OPUS, self.FLASH], 0.0)
        catalog.record("b@x.com", [self.SONNET, self.NEON_XHIGH], 0.0)
        catalog.record("c@x.com", [self.OPUS, self.FLASH], 0.0)
        return catalog

    def test_the_preferred_default_model_wins_over_listing_order(self) -> None:
        catalog = self._catalog()
        self.assertEqual(model_for_family("b@x.com", "claude", catalog), self.SONNET)
        self.assertEqual(model_for_family("b@x.com", "gemini", catalog), self.NEON_XHIGH)

    def test_a_listed_same_family_model_is_the_fallback(self) -> None:
        catalog = self._catalog()
        self.assertEqual(model_for_family("a@x.com", "claude", catalog), self.OPUS)
        self.assertEqual(model_for_family("a@x.com", "gemini", catalog), self.FLASH)

    def test_family_model_reads_a_raw_list_with_the_same_preference(self) -> None:
        self.assertEqual(family_model([self.FLASH, self.OPUS], "claude"), self.OPUS)
        self.assertEqual(family_model([self.FLASH, self.SONNET], "claude"), self.SONNET)
        self.assertEqual(family_model([self.OPUS, self.NEON_XHIGH], "gemini"), self.NEON_XHIGH)
        self.assertIsNone(family_model([self.FLASH], "claude"))
        self.assertIsNone(family_model([], "gemini"))
        self.assertIsNone(family_model(None, "claude"))

    def test_an_unknown_list_or_missing_family_offers_no_model(self) -> None:
        catalog = self._catalog()
        self.assertIsNone(model_for_family("nobody@x.com", "claude", catalog))
        catalog.record("d@x.com", [self.FLASH], 0.0)
        self.assertIsNone(model_for_family("d@x.com", "claude", catalog))
        self.assertEqual(
            cross_family_models(["a@x.com", "b@x.com", "d@x.com"], "claude", catalog),
            {"a@x.com": self.OPUS, "b@x.com": self.SONNET},
        )


class ExpiryTest(unittest.TestCase):
    def test_an_account_whose_window_resets_soon_goes_first(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(40, 1.0), g5=(40, 1.0)),
            "b": with_resets(NOW, gw=(90, 72.0), g5=(90, 72.0)),
        }
        self.assertEqual(rank(["b", "a"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])

    def test_outside_six_hours_user_weight_still_goes_first(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(30, 10.0)),
            "b": with_resets(NOW, gw=(20, 20.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {"b": 80}, now=NOW), ["b", "a"])

    def test_the_earliest_reset_among_both_families_sets_the_wait_deadline(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(0, 2.0), g5=(0, 0.5), cw=(0, 5.0), c5=(0, 3.0)),
            "b": AccountQuota("error", with_resets(NOW, gw=(0, 0.1)).buckets),
            "c": with_resets(NOW, cw=(0, 1.0)),
        }
        self.assertEqual(earliest_window_reset(["a", "b", "c"], cached, NOW), NOW + 0.5 * 3600)
        self.assertIsNone(earliest_window_reset(["b", "missing"], cached, NOW))
        self.assertIsNone(earliest_window_reset([], cached, NOW))

    def test_an_earlier_reset_lifts_a_smaller_quota_over_a_larger_one(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(21, 100.0)),
            "b": with_resets(NOW, gw=(90, 101.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])

    def test_the_earliest_weekly_reset_wins_among_accounts(self) -> None:
        cached = {
            "qyayun2020": with_resets(NOW, gw=(37, 63.0), g5=(81, 5.0)),
            "yululiu2027": with_resets(NOW, gw=(100, 149.0), g5=(100, 5.0)),
        }
        self.assertEqual(
            rank(["yululiu2027", "qyayun2020"], "x", cached, "gemini", {}, now=NOW),
            ["qyayun2020", "yululiu2027"],
        )

    def test_the_same_reset_still_prefers_more_quota_left(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(30, 5.0)),
            "b": with_resets(NOW, gw=(80, 5.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["b", "a"])

    def test_a_low_quota_account_about_to_reset_goes_first(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(10, 0.1)),
            "b": with_resets(NOW, gw=(30, 100.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])

    def test_a_missing_or_unreadable_reset_carries_no_deadline(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(50, None)),
            "b": AccountQuota("ok", {"gw": Bucket(50, "not a time")}),
            "c": with_resets(NOW, gw=(50, 10.0)),
        }
        self.assertEqual(
            rank(["a", "b", "c"], "x", cached, "gemini", {}, now=NOW),
            ["c", "a", "b"],
        )

    def test_a_window_whose_reset_passed_counts_as_full_and_carries_no_deadline(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(50, None)),
            "b": with_resets(NOW, gw=(20, -1.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["b", "a"])

    def test_a_5h_window_that_has_reset_leaves_the_weekly_budget_most_urgent(self) -> None:
        cached = {
            "qyayun2023": with_resets(NOW, gw=(50, 0.6), g5=(0, -0.25)),
            "yululiu2018": with_resets(NOW, gw=(75, 19.0), g5=(24, 1.7)),
            "yululiu2026": with_resets(NOW, gw=(85, 71.0), g5=(100, 4.5)),
        }
        self.assertEqual(
            rank(
                ["qyayun2023", "yululiu2018", "yululiu2026"],
                "x",
                cached,
                "gemini",
                {},
                now=NOW,
            ),
            ["qyayun2023", "yululiu2018", "yululiu2026"],
        )

    def test_the_bottleneck_window_sets_the_deadline_not_a_side_window(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(20, 72.0), g5=(80, 1.0)),
            "b": with_resets(NOW, gw=(30, 24.0), g5=(30, 24.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["b", "a"])

    def test_a_5h_bottleneck_with_a_late_weekly_reset_gives_way_to_the_weekly_budget(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(99, 166.52), g5=(94, 4.41)),
            "b": with_resets(NOW, gw=(71, 4.98), g5=(86, 4.17)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["b", "a"])

    def test_a_5h_bottleneck_is_urgent_when_its_weekly_window_resets_soon(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(50, 1.0), g5=(20, 4.0)),
            "b": with_resets(NOW, gw=(80, 24.0), g5=(80, 24.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])

    def test_a_plan_without_a_weekly_window_falls_back_to_the_bottleneck_reset(self) -> None:
        cached = {
            "a": with_resets(NOW, g5=(40, 1.0)),
            "b": with_resets(NOW, g5=(90, 72.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])

    def test_a_tied_bottleneck_follows_the_weekly_reset(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(20, 5.0), g5=(20, 1.0)),
            "b": with_resets(NOW, gw=(20, 3.0), g5=(20, 3.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["b", "a"])

    def test_a_tied_5h_window_resetting_sooner_does_not_shorten_the_weekly_deadline(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(20, 100.0), g5=(20, 0.5)),
            "b": with_resets(NOW, gw=(50, 10.0), g5=(100, 1.0)),
        }
        self.assertEqual(rank(["b", "a"], "x", cached, "gemini", {}, now=NOW), ["b", "a"])

    def test_a_tied_bottleneck_uses_the_weekly_reset_when_it_is_the_sooner_one(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(20, 0.5), g5=(20, 4.0)),
            "b": with_resets(NOW, gw=(30, 1.0), g5=(30, 1.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])

    def test_a_higher_weight_still_overrides_an_earlier_reset(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(40, 1.0)),
            "b": with_resets(NOW, gw=(40, 100.0)),
        }
        order = rank(["a", "b"], "x", cached, "gemini", {"b": 51}, now=NOW)
        self.assertEqual(order, ["b", "a"])

    def test_expiring_ties_fall_back_to_weight_then_quota(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(30, 2.0)),
            "b": with_resets(NOW, gw=(40, 2.0)),
            "c": with_resets(NOW, gw=(20, 2.0)),
        }
        order = rank(["a", "b", "c"], "x", cached, "gemini", {"c": 80, "a": 60}, now=NOW)
        self.assertEqual(order, ["c", "a", "b"])

    def test_a_refused_account_stays_last_whatever_its_reset(self) -> None:
        refused = with_resets(NOW, gw=(90, 1.0))
        cached = {
            "a": with_resets(NOW, gw=(30, 100.0)),
            "b": AccountQuota("ineligible", refused.buckets),
        }
        order = rank(["b", "a"], "x", cached, "gemini", {"b": 100}, now=NOW)
        self.assertEqual(order, ["a", "b"])

    def test_a_non_ok_report_carries_no_deadline_whatever_buckets_it_lists(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(50, 100.0)),
            "b": AccountQuota("error", with_resets(NOW, gw=(50, 1.0)).buckets),
        }
        self.assertEqual(rank(["b", "a"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])

    def test_an_unfamiliar_model_judges_the_deadline_by_all_four_buckets(self) -> None:
        cached = {
            "a": with_resets(NOW, gw=(90, 1.0), g5=(90, 1.0), cw=(10, 100.0), c5=(10, 100.0)),
            "b": with_resets(NOW, gw=(30, 10.0), g5=(30, 10.0), cw=(30, 10.0), c5=(30, 10.0)),
        }
        self.assertEqual(rank(["a", "b"], "x", cached, None, {}, now=NOW), ["b", "a"])
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}, now=NOW), ["a", "b"])
