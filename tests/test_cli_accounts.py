"""agy-core `accounts`: what the app is told about each account."""

from __future__ import annotations

import json
import unittest
from collections.abc import Mapping
from unittest import mock

from agylib.catalog import Model, ModelCatalog
from agylib.quota import AccountQuota, Bucket
from agylib.usage_cache import UsageCache
from tests.core_command import A, B, C, CoreCommandTest
from tests.support import ACCOUNTS


class AccountsCommandTest(CoreCommandTest):
    def accounts(self) -> list[Mapping[str, object]]:
        listed = self.result("accounts")["accounts"]
        assert isinstance(listed, list)
        return listed

    @staticmethod
    def quota_of(item: Mapping[str, object]) -> Mapping[str, object]:
        quota = item["quota"]
        assert isinstance(quota, dict)
        return quota

    def test_lists_accounts_with_login_type_rotation_group_and_the_live_slot(self) -> None:
        self.set_groups({A: "Pro", C: "个人"})
        payload = self.result("accounts")
        self.assertEqual(payload["slot_email"], A)
        listed = self.accounts()
        self.assertEqual([item["email"] for item in listed], ACCOUNTS)
        self.assertEqual([item["rotation_group"] for item in listed], ["Pro", None, "个人"])
        self.assertTrue(
            all(item["has_login"] and item["auth_method"] == "oauth" for item in listed)
        )
        self.assertEqual(listed[0]["quota"], {"state": "unknown"})

    def test_accounts_that_took_part_in_rotation_before_groups_existed_share_one_group(
        self,
    ) -> None:
        self.env.rotation_groups_file.with_name("agy-manual-only.txt").write_text(f"{B}\n")
        self.assertEqual(
            [item["rotation_group"] for item in self.accounts()], ["默认", None, "默认"]
        )

    def test_an_account_without_a_stored_login_is_flagged(self) -> None:
        self.keychain.delete("gemini-agy-backup", C)
        item = self.accounts()[2]
        self.assertEqual((item["has_login"], item["auth_method"]), (False, ""))

    def test_quota_comes_from_the_cache_and_marks_data_kept_after_a_failure(self) -> None:
        cache = UsageCache(path=self.env.cache_path)
        now = 1_000_000.0
        ok = AccountQuota("ok", {"gw": Bucket(90, "2026-11-20T00:00:00Z")})
        cache.record(A, ok, now)
        cache.record(B, ok, now - 100)
        cache.record(B, AccountQuota("timeout"), now)
        cache.save()
        with mock.patch("agylib.cli_core.time.time", return_value=now + 5):
            listed = self.accounts()
        fresh, stale = listed[0]["quota"], listed[1]["quota"]
        assert isinstance(fresh, dict) and isinstance(stale, dict)
        self.assertEqual(fresh["state"], "ok")
        self.assertEqual(fresh["buckets"], {"gw": {"pct": 90, "reset": "2026-11-20T00:00:00Z"}})
        self.assertEqual(
            (stale["state"], stale["failure"], stale["failures"]),
            ("ok", "timeout", 1),
        )
        self.assertEqual(stale["stale_for"], 105.0)

    def test_the_raw_text_of_a_failed_probe_stays_out_of_the_app_data(self) -> None:
        cache = UsageCache(path=self.env.cache_path)
        cache.record(A, AccountQuota("error", message="rpc error: code = Unavailable"), 1.0)
        cache.save()
        quota = self.accounts()[0]["quota"]
        assert isinstance(quota, dict)
        self.assertEqual(quota["state"], "error")
        self.assertNotIn("message", quota)

    def test_a_refused_location_is_told_apart_from_other_refusals(self) -> None:
        cache = UsageCache(path=self.env.cache_path)
        cache.record(A, AccountQuota("unsupported_region"), 1.0)
        cache.record(B, AccountQuota("ineligible"), 1.0)
        cache.save()
        listed = self.accounts()
        region, other = listed[0]["quota"], listed[1]["quota"]
        assert isinstance(region, dict) and isinstance(other, dict)
        self.assertEqual((region["state"], other["state"]), ("unsupported_region", "ineligible"))

    def test_models_each_account_may_select_come_from_its_own_list(self) -> None:
        neon = Model("gemini-4-neon-high", "Gemini 4 Neon (High)")
        sonnet = Model("claude-sonnet-4-6", "Claude Sonnet 4.6 (Thinking)")
        catalog = ModelCatalog(path=self.env.models_cache)
        catalog.record(A, [neon], 1.0)
        catalog.record(B, [sonnet], 1.0)
        catalog.save()
        listed = self.accounts()
        self.assertEqual(listed[0]["available_models"], [neon.to_json()])
        self.assertEqual(listed[1]["available_models"], [sonnet.to_json()])

    def test_an_account_whose_list_is_not_known_has_no_such_entry(self) -> None:
        catalog = ModelCatalog(path=self.env.models_cache)
        catalog.record(A, [Model("m", "M")], 1.0)
        catalog.record(B, None, 1.0)
        catalog.save()
        listed = self.accounts()
        self.assertIn("available_models", listed[0])
        self.assertNotIn("available_models", listed[1])
        self.assertNotIn("available_models", listed[2])

    def test_each_account_lists_the_models_from_its_own_last_good_answer(self) -> None:
        cache = UsageCache(path=self.env.cache_path)
        flash = {"gemini": ("Gemini 3.8 Flash",)}
        newer = {"gemini": ("Gemini 4 Neon", "Gemini 3.8 Flash"), "claude": ("Claude Opus 5.5",)}
        cache.record(A, AccountQuota("ok", members=flash), 1.0)
        cache.record(B, AccountQuota("ok", members=newer), 1.0)
        cache.record(C, AccountQuota("ok", members=newer), 1.0)
        # A failed probe says nothing about what the account may use.
        cache.record(C, AccountQuota("timeout"), 2.0)
        cache.save()
        self.assertEqual(
            [self.quota_of(item).get("models") for item in self.accounts()],
            [
                {"gemini": ["Gemini 3.8 Flash"]},
                {"gemini": ["Gemini 4 Neon", "Gemini 3.8 Flash"], "claude": ["Claude Opus 5.5"]},
                {"gemini": ["Gemini 4 Neon", "Gemini 3.8 Flash"], "claude": ["Claude Opus 5.5"]},
            ],
        )

    def test_an_answer_that_names_no_models_adds_no_model_list(self) -> None:
        cache = UsageCache(path=self.env.cache_path)
        cache.record(A, AccountQuota("ok", {"gw": Bucket(90, "t")}), 1.0)
        cache.record(B, AccountQuota("unsupported_region"), 1.0)
        cache.save()
        for item in self.accounts()[:2]:
            self.assertNotIn("models", self.quota_of(item))
        self.assertNotIn("groups", self.result("accounts"))

    def test_the_snapshot_carries_the_experimental_quota_estimate(self) -> None:
        quota = self.result("accounts")["quota_estimates"]
        assert isinstance(quota, dict)
        self.assertTrue(quota["experimental"])
        self.assertEqual(quota["plan"], "Google AI Pro")
        self.assertEqual(quota["source"], "built-in")
        models = quota["models"]
        assert isinstance(models, list)
        self.assertEqual([item["id"] for item in models], ["gemini-4-neon", "gemini-4-helium"])
        self.assertEqual([item["weight"] for item in models], [1.0, 0.49])

    def test_no_slot_login_is_reported_as_none(self) -> None:
        with self.env.store.locked():
            self.env.store.clear_slot()
        self.assertIsNone(self.result("accounts")["slot_email"])

    def test_warmup_states_come_from_the_warmup_file_and_account_models(self) -> None:
        future = "2099-01-01T00:00:00Z"
        now = 1_000_000.0
        unused = AccountQuota("ok", {"gw": Bucket(100, ""), "cw": Bucket(100, "")})
        cache = UsageCache(path=self.env.cache_path)
        cache.record(A, unused, now)
        cache.record(B, AccountQuota("ok", {"gw": Bucket(80, future), "cw": Bucket(100, "")}), now)
        cache.save()
        catalog = ModelCatalog(path=self.env.models_cache)
        catalog.record(
            A,
            [
                Model("gemini-4-neon-xhigh", "Gemini 4 Neon (XHigh)"),
                Model("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)"),
            ],
            now,
        )
        catalog.save()
        self.env.warmup_file.write_text(
            json.dumps(
                {
                    "accounts": {
                        A: {
                            "gemini": {"attempt_at": now - 5, "phase": "warming"},
                            "claude": {"attempt_at": now - 5},
                        },
                        B: {
                            "claude": {
                                "attempt_at": now - 5,
                                "phase": "warmed",
                                "reset_at": 4070908800.0,
                            }
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
        with mock.patch("agylib.cli_core.time.time", return_value=now):
            listed = self.accounts()
        self.assertEqual(
            listed[0]["warmup"],
            {
                "gemini": {"status": "warming"},
                "claude": {"status": "pending", "retry_at": now - 5 + 3600.0},
            },
        )
        # B's warmed reset does not match its current weekly reset, so it is not shown as warmed.
        self.assertNotIn("warmup", listed[1])
        self.assertNotIn("warmup", listed[2])


if __name__ == "__main__":
    unittest.main()
