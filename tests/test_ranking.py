"""Which account automatic switching tries first: the quota figure and the order of candidates."""

from __future__ import annotations

import unittest

from agylib.account_probe import quota_from_result
from agylib.account_weights import DEFAULT_WEIGHT
from agylib.quota import AccountQuota, Bucket, Status
from agylib.selection import rank, score
from tests.probe_results import WEEKLY_ONLY
from tests.quota_figures import ok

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
        self.assertEqual(score(quota, "gemini"), 35)
        self.assertEqual(score(quota, "claude"), 10)
        self.assertEqual(score(quota, None), 10)

    def test_unusable_accounts_score_minus_one(self) -> None:
        for status in UNUSABLE:
            self.assertEqual(score(AccountQuota(status), "gemini"), -1, status)

    def test_a_status_other_than_ok_never_counts_whatever_buckets_it_carries(self) -> None:
        # The cache file is external input: nothing stops an entry from pairing a
        # failed status with leftover healthy buckets.
        for status in UNUSABLE:
            self.assertEqual(score(AccountQuota(status, ok().buckets), "gemini"), -1, status)

    def test_a_bucket_the_report_lacks_neither_limits_nor_disqualifies(self) -> None:
        # A plan may have no window of some kind (a weekly-only one has no 5-hour window), so a
        # bucket without a figure says nothing: it is not 0% either.
        partial = AccountQuota(
            "ok", {"gw": Bucket(90), "g5": Bucket(-1), "cw": Bucket(90), "c5": Bucket(90)}
        )
        self.assertEqual(score(partial, "gemini"), 90)
        self.assertEqual(score(partial, "claude"), 90)
        weekly_only = AccountQuota("ok", {"gw": Bucket(90)})
        self.assertEqual(score(weekly_only, "gemini"), 90)
        self.assertEqual(score(weekly_only, None), 90)
        self.assertEqual(score(AccountQuota("ok", {"gw": Bucket(0)}), "gemini"), 0)

    def test_a_family_the_report_has_no_figure_for_is_unknown(self) -> None:
        weekly_only = AccountQuota("ok", {"gw": Bucket(90)})
        self.assertEqual(score(weekly_only, "claude"), -1)
        self.assertEqual(score(AccountQuota("ok"), "gemini"), -1)
        unread = AccountQuota("ok", {"gw": Bucket(-1), "g5": Bucket(-1)})
        self.assertEqual(score(unread, "gemini"), -1)
        self.assertEqual(score(unread, None), -1)

    def test_the_weekly_only_plan_agy_reports_is_judged_by_its_weekly_window(self) -> None:
        quota = quota_from_result(WEEKLY_ONLY)
        self.assertEqual(score(quota, "gemini"), 98)
        self.assertEqual(score(quota, "claude"), -1)
        self.assertEqual(score(quota, None), 98)


class RankTest(unittest.TestCase):
    def test_best_cached_first_current_excluded_ties_keep_file_order(self) -> None:
        cached = {
            "a": ok(gw=10),
            "b": ok(gw=90),
            "c": ok(gw=50),
            "d": ok(gw=50),
            "e": AccountQuota("error"),
        }
        order = rank(["a", "b", "c", "d", "e", "f"], "b", cached, "gemini", {})
        self.assertEqual(order, ["c", "d", "a", "e", "f"])

    def test_family_decides_the_order(self) -> None:
        cached = {"a": ok(gw=10, cw=90), "b": ok(gw=90, cw=10)}
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini", {}), ["b", "a"])
        self.assertEqual(rank(["a", "b"], "x", cached, "claude", {}), ["a", "b"])

    def test_a_higher_weight_goes_first_whatever_the_quota(self) -> None:
        cached = {"a": ok(gw=90), "b": ok(gw=20), "c": ok(gw=60)}
        order = rank(["a", "b", "c"], "x", cached, "gemini", {"b": 80, "c": 20})
        self.assertEqual(order, ["b", "a", "c"])

    def test_quota_only_orders_accounts_the_user_weighs_alike(self) -> None:
        cached = {"a": ok(gw=10), "b": ok(gw=90), "c": ok(gw=50)}
        # An account set to the default weight is the same as one never set; only c stands out.
        order = rank(["a", "b", "c"], "x", cached, "gemini", {"a": DEFAULT_WEIGHT, "c": 51})
        self.assertEqual(order, ["c", "b", "a"])

    def test_a_refused_account_goes_last_however_much_it_weighs(self) -> None:
        cached = {"a": ok(gw=10), "b": AccountQuota("ineligible")}
        self.assertEqual(rank(["b", "a"], "x", cached, "gemini", {"b": 100}), ["a", "b"])

    def test_an_account_known_to_be_refused_goes_last_not_away(self) -> None:
        cached = {
            "a": ok(gw=10),
            "b": AccountQuota("ineligible"),
            "c": AccountQuota("unsupported_region"),
            "d": AccountQuota("error"),
        }
        # Only a refusal of the account itself is lasting: a failed probe, a refused location
        # (it follows the network) and an uncached account are all unknown, in file order.
        order = rank(["a", "b", "c", "d", "e"], "x", cached, "gemini", {})
        self.assertEqual(order, ["a", "c", "d", "e", "b"])
