"""refresh_stale and the model catalog: when lists are fetched, and what a failure may touch."""

from __future__ import annotations

import unittest

from agylib import account_probe
from agylib.catalog import CATALOG_TTL_SECONDS, ModelCatalog
from agylib.probe import AgyResult
from tests.probe_results import GOOD, LOCATION_REFUSAL, MODELS_OK, REAL_USAGE, STANDARD_LIST
from tests.refresh_harness import NOW, STANDARD_MODELS, A, B, C, RefreshHarness
from tests.support import ACCOUNTS

NO_LIST = {
    "timeout": AgyResult(-1, "", "查询超时", "timeout"),
    "browser login": AgyResult(-1, "", "login failed", "oauth_prompt"),
    "exit status": AgyResult(1, STANDARD_LIST, "error"),
    "empty output": AgyResult(0, "", ""),
}


class ModelsFromResultTest(unittest.TestCase):
    def test_a_list_comes_only_from_a_clean_exit_with_models_on_stdout(self) -> None:
        self.assertEqual(account_probe.models_from_result(MODELS_OK), list(STANDARD_MODELS))
        for name, result in NO_LIST.items():
            with self.subTest(name):
                self.assertIsNone(account_probe.models_from_result(result))


class FetchModelsTest(RefreshHarness):
    def _catalog(self) -> ModelCatalog:
        return ModelCatalog.load(self.catalog_path)

    def test_the_list_is_fetched_alongside_the_quota_probe_without_slot_writes(self) -> None:
        self._seed_catalog()
        self._refresh()
        for email in ACCOUNTS:
            self.assertEqual(self.runs.count(("usage", email)), 1)
            self.assertEqual(self.runs.count(("models", email)), 1)
            self.assertEqual(self._catalog().models(email), STANDARD_MODELS)
        self.assertEqual(self.store.slot_raw(), self.live_raw)

    def test_fresh_lists_are_left_alone_even_when_the_quota_is_forced(self) -> None:
        self._refresh(force=True)
        self.assertEqual((set(self.probed), self.listed), (set(ACCOUNTS), []))

    def test_a_list_a_day_old_is_fetched_again(self) -> None:
        self.now = NOW + CATALOG_TTL_SECONDS
        self._seed_settled_quota(at=self.now - 5)
        self._refresh()
        self.assertEqual((set(self.probed), set(self.listed)), (set(ACCOUNTS), set(ACCOUNTS)))

    def test_an_account_that_only_lacks_its_list_is_probed_for_it(self) -> None:
        self._seed_settled_quota()
        self._seed_catalog(A, B)
        self._refresh()
        self.assertEqual((self.probed, self.listed), ([C], [C]))

    def test_an_account_whose_quota_reveals_new_models_fetches_its_list(self) -> None:
        self._seed_settled_quota()
        self._seed_catalog(*ACCOUNTS)
        usage_g4 = REAL_USAGE.replace(
            "Models within this group: Gemini 3.8 Flash",
            "Models within this group: Gemini 4 Neon, Gemini 3.8 Flash",
        )
        self.script[A] = [AgyResult(0, usage_g4, "")]
        ok_g4 = account_probe.quota_from_result(AgyResult(0, usage_g4, ""))
        ok = account_probe.quota_from_result(GOOD)
        self._seed_cache(a=(ok_g4, NOW - 5), b=(ok, NOW - 5), c=(ok, NOW - 5))
        self._refresh()
        self.assertEqual((self.probed, self.listed), ([A], [A]))

    def test_a_failed_fetch_never_changes_the_quota(self) -> None:
        for name, result in NO_LIST.items():
            with self.subTest(name):
                self._seed_catalog(A, C)
                self.models_script[B] = [result]
                cache = self._refresh()
                self.assertEqual(self._status(cache, B), ("ok", 0))
                self.assertIsNone(self._catalog().models(B))

    def test_a_failed_fetch_keeps_the_older_list(self) -> None:
        self._seed_catalog(A, C)
        stale = ModelCatalog.load(self.catalog_path)
        stale.record(B, STANDARD_MODELS[:2], NOW - CATALOG_TTL_SECONDS - 1)
        stale.save()
        self.models_script[B] = [NO_LIST["timeout"]]
        self._refresh()
        self.assertEqual(self.listed, [B])
        self.assertEqual(self._catalog().models(B), STANDARD_MODELS[:2])

    def test_a_list_that_keeps_failing_is_asked_for_less_and_less_often(self) -> None:
        self._seed_settled_quota()
        self._seed_catalog(A, C)
        self.models_script[B] = [NO_LIST["timeout"]] * 10
        fetched_at: list[int] = []
        for second in range(0, 930, 30):
            self.now = NOW + second
            before = self.listed.count(B)
            self._refresh()
            if self.listed.count(B) > before:
                fetched_at.append(second)
        self.assertEqual(fetched_at, [0, 60, 180, 420, 900])
        self.assertEqual(self.probed.count(A) + self.probed.count(C), 0)

    def test_accounts_that_cannot_use_agy_are_neither_asked_nor_probed_again(self) -> None:
        self._seed_catalog(A, C)
        self.script[B] = [LOCATION_REFUSAL]
        self._refresh()
        self.assertEqual(self.listed, [])
        self.calls.clear()
        self._refresh()
        self.assertEqual(self.calls, [])

    def test_lists_of_accounts_no_longer_configured_are_dropped(self) -> None:
        self._seed_catalog(B, C, "gone@x.com")
        self._refresh()
        self.assertIsNone(self._catalog().models("gone@x.com"))
        self.assertEqual(self._catalog().models(A), STANDARD_MODELS)


if __name__ == "__main__":
    unittest.main()
