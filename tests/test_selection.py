from __future__ import annotations

import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from agylib import refresh, selection
from agylib.accounts import AccountStore
from agylib.catalog import Model, ModelCatalog
from agylib.probe import AgyResult
from agylib.quota import AccountQuota, Bucket, Status
from agylib.selection import Choice, Family, Need, family_of, need_of, pick_account, rank, score
from agylib.usage_cache import CACHE_TTL_SECONDS, UsageCache, advance
from tests.probe_results import REAL_USAGE
from tests.refresh_harness import NOW, A, B, C, RefreshHarness
from tests.support import ACCOUNTS, FakeKeychain

UNUSABLE: tuple[Status, ...] = (
    "error",
    "no_keychain",
    "ineligible",
    "unsupported_region",
    "parse_err",
    "auth_failed",
    "timeout",
)


def ok(gw: int = 100, g5: int = 100, cw: int = 100, c5: int = 100) -> AccountQuota:
    buckets = {"gw": Bucket(gw), "g5": Bucket(g5), "cw": Bucket(cw), "c5": Bucket(c5)}
    return AccountQuota("ok", buckets)


class FamilyTest(unittest.TestCase):
    def test_models(self) -> None:
        self.assertEqual(family_of("gemini-3.8-flash-high"), "gemini")
        self.assertEqual(family_of("Gemini-Pro"), "gemini")
        self.assertEqual(family_of("claude-sonnet-4"), "claude")
        self.assertEqual(family_of("gpt-oss-120b"), "claude")
        self.assertIsNone(family_of("mystery"))
        self.assertIsNone(family_of(""))


NEON = Model("gemini-4-neon-high", "Gemini 4 Neon (High)")
FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")


def catalog_of(**lists: list[Model]) -> ModelCatalog:
    """A catalog in which the account named `a`, `b`, ... lists the given models."""
    catalog = ModelCatalog()
    for name, models in lists.items():
        catalog.record(f"{name}@x.com", models, 0.0)
    return catalog


class NeedTest(unittest.TestCase):
    catalog = catalog_of(a=[NEON, FLASH], b=[FLASH], c=[NEON, FLASH])

    def test_the_model_is_held_when_the_account_it_ran_on_lists_it(self) -> None:
        need = need_of(NEON.id, self.catalog, ["a@x.com"])
        self.assertEqual(need, Need("gemini", NEON))
        self.assertEqual((need.model_id, need.label), (NEON.id, NEON.name))

    def test_the_model_is_not_held_when_that_account_does_not_list_it(self) -> None:
        # agy may name a model differently from `agy models`; such a session switches as ever.
        for listed_on in (["b@x.com"], ["nobody@x.com"], []):
            need = need_of(NEON.id, self.catalog, listed_on)
            self.assertEqual((need.model, need.model_id, need.family), (None, None, "gemini"))
        self.assertEqual(need_of("", self.catalog, ["a@x.com"]), Need(None))

    def test_the_family_follows_the_model_name(self) -> None:
        self.assertEqual(need_of("claude-sonnet-4-6", ModelCatalog(), []).family, "claude")

    def test_only_accounts_that_list_a_held_model_are_capable(self) -> None:
        need = Need("gemini", NEON)
        everyone = ["a@x.com", "b@x.com", "c@x.com", "d@x.com"]
        self.assertEqual(need.capable(everyone, self.catalog), ["a@x.com", "c@x.com"])
        self.assertEqual(need.capable(everyone, self.catalog, exclude="a@x.com"), ["c@x.com"])

    def test_everyone_but_the_excluded_is_capable_when_no_model_is_held(self) -> None:
        everyone = ["a@x.com", "b@x.com", "d@x.com"]
        self.assertEqual(Need("gemini").capable(everyone, self.catalog, "a@x.com"), everyone[1:])

    def test_a_shortage_of_models_is_told_apart_from_a_shortage_of_quota(self) -> None:
        held = Need("gemini", NEON)
        self.assertEqual(held.shortage([]), "没有其它账号支持 Gemini 4 Neon (High)，保持当前会话")
        self.assertEqual(held.shortage(["c@x.com"]), "其余账号额度均不足，保持当前会话")
        self.assertEqual(Need("gemini").shortage([]), "其余账号额度均不足，保持当前会话")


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

    def test_an_unknown_bucket_of_the_family_disqualifies(self) -> None:
        partial = AccountQuota(
            "ok", {"gw": Bucket(90), "g5": Bucket(-1), "cw": Bucket(90), "c5": Bucket(90)}
        )
        self.assertEqual(score(partial, "gemini"), -1)
        self.assertEqual(score(partial, "claude"), 90)
        missing = AccountQuota("ok", {"gw": Bucket(90)})
        self.assertEqual(score(missing, "gemini"), -1)


class RankTest(unittest.TestCase):
    def test_best_cached_first_current_excluded_ties_keep_file_order(self) -> None:
        cached = {
            "a": ok(gw=10),
            "b": ok(gw=90),
            "c": ok(gw=50),
            "d": ok(gw=50),
            "e": AccountQuota("error"),
        }
        order = rank(["a", "b", "c", "d", "e", "f"], "b", cached, "gemini")
        self.assertEqual(order, ["c", "d", "a", "e", "f"])

    def test_family_decides_the_order(self) -> None:
        cached = {"a": ok(gw=10, cw=90), "b": ok(gw=90, cw=10)}
        self.assertEqual(rank(["a", "b"], "x", cached, "gemini"), ["b", "a"])
        self.assertEqual(rank(["a", "b"], "x", cached, "claude"), ["a", "b"])

    def test_accounts_known_to_be_refused_are_left_out(self) -> None:
        cached = {
            "a": ok(gw=10),
            "b": AccountQuota("ineligible"),
            "c": AccountQuota("unsupported_region"),
            "d": AccountQuota("error"),
        }
        # A failed probe says nothing lasting about an account, and an uncached one is unknown.
        self.assertEqual(rank(["a", "b", "c", "d", "e"], "x", cached, "gemini"), ["a", "d", "e"])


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
    ) -> Choice | None:
        """Pick among `answers`' accounts; `answers` is what agy says when asked about each."""

        def ask(_store: AccountStore, accounts: list[str], **options: object) -> UsageCache:
            (email,) = accounts
            self.asked.append(email)
            self.ask_options.append(options)
            answered = UsageCache()
            answered.record(email, answers[email], 1.0)
            return answered

        known = (
            cached
            if isinstance(cached, UsageCache)
            else UsageCache({email: advance(None, quota, 0.0) for email, quota in cached.items()})
        )
        with (
            mock.patch.object(selection, "refresh_stale", side_effect=ask),
            mock.patch.object(selection, "load_accounts", return_value=ROSTER),
            mock.patch.object(UsageCache, "load", return_value=known),
        ):
            return pick_account(self.store, [*answers, "cur"], "cur", family, self.cancel)

    def test_stops_at_the_first_good_account_in_cache_order(self) -> None:
        answers = {"a": ok(gw=90), "b": ok(gw=90), "c": ok(gw=90)}
        cached = {"a": ok(gw=10), "b": ok(gw=80), "c": ok(gw=99)}
        self.assertEqual(self._pick(answers, cached), Choice("c", 90))
        self.assertEqual(self.asked, ["c"])

    def test_each_candidate_is_asked_alone_without_model_lists_and_keeping_the_roster(self) -> None:
        self._pick({"a": ok(gw=90)}, {})
        self.assertEqual(
            self.ask_options,
            [{"retain_accounts": ROSTER, "with_models": False, "cancel": self.cancel}],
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

    def test_an_account_that_cannot_be_asked_is_passed_over(self) -> None:
        answers = {"a": AccountQuota("timeout"), "b": ok(gw=40)}
        cached = {"a": ok(gw=90), "b": ok(gw=50)}
        self.assertEqual(self._pick(answers, cached), Choice("b", 40))
        self.assertEqual(self.asked, ["a", "b"])

    def test_falls_back_to_the_best_account_with_any_quota(self) -> None:
        answers = {"a": ok(gw=5), "b": ok(gw=15), "c": ok(gw=0), "d": AccountQuota("error")}
        self.assertEqual(self._pick(answers, {}), Choice("b", 15))
        self.assertEqual(sorted(self.asked), ["a", "b", "c", "d"])

    def test_nothing_usable(self) -> None:
        answers = {"a": ok(gw=0), "b": AccountQuota("ineligible")}
        self.assertIsNone(self._pick(answers, {}))

    def test_an_account_the_cache_knows_to_be_refused_is_never_asked(self) -> None:
        answers = {"a": ok(gw=0), "b": ok(gw=90)}
        cached = {"a": ok(gw=50), "b": AccountQuota("unsupported_region")}
        self.assertIsNone(self._pick(answers, cached))
        self.assertEqual(self.asked, ["a"])

    def test_family_is_respected(self) -> None:
        answers = {"a": ok(gw=0, cw=90)}
        self.assertIsNone(self._pick(answers, {}, "gemini"))
        self.assertEqual(self._pick(answers, {}, "claude"), Choice("a", 90))


class PickWithRefreshTest(RefreshHarness):
    """`pick_account` on the real refresh: what the cache still vouches for is not asked again."""

    def _pick(self, accounts: list[str]) -> Choice | None:
        original_load = UsageCache.load
        asked = partial(
            refresh.refresh_stale,
            cache_path=self.cache_path,
            catalog_path=self.catalog_path,
            home_root=self.home_root,
            clock=lambda: self.now,
        )
        with (
            mock.patch.object(selection, "refresh_stale", asked),
            mock.patch.object(selection, "load_accounts", return_value=ACCOUNTS),
            mock.patch.object(
                UsageCache, "load", side_effect=lambda _path=None: original_load(self.cache_path)
            ),
        ):
            return pick_account(self.store, accounts, A, "gemini", threading.Event())

    def test_a_recent_answer_stands_without_asking_agy(self) -> None:
        self._seed_settled_quota(at=NOW - CACHE_TTL_SECONDS + 60)
        self.assertEqual(self._pick([B, C]), Choice(B, 30))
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


if __name__ == "__main__":
    unittest.main()
