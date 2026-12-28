from __future__ import annotations

import json
import unittest
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import get_args

from agylib import quota
from agylib.quota import (
    AccountQuota,
    Bucket,
    Status,
    Usage,
    UsageRow,
    bucket_key,
    bucket_pct,
    reset_epoch,
)
from tests.support import FIXTURES

REAL_USAGE = (FIXTURES / "usage_real.json").read_text(encoding="utf-8")
# An account that also gets the Gemini 4 models and, beside the two usual groups, a group for
# one of them whose quota is separate.
GEMINI4_USAGE = (FIXTURES / "usage_gemini4.json").read_text(encoding="utf-8")
CLAUDE_MODELS = ("Claude Sonnet 4.6", "Claude Opus 4.6", "GPT-OSS 120B")
# How agy's own report introduces the models of a group (as in the captures above).
MODELS_INTRO = "Models within this group: "
ALL_STATUSES: tuple[Status, ...] = (
    "ok",
    "no_keychain",
    "ineligible",
    "unsupported_region",
    "parse_err",
    "auth_failed",
    "timeout",
    "error",
)

# (window, remaining fraction, reset time)
BucketSpec = tuple[str, float, str]


def usage_json(*groups: tuple[str, str, Sequence[BucketSpec]]) -> str:
    """The shape `agy -p /usage --output-format json` prints, reduced to what is read."""
    listed = [
        {
            "name": name,
            "description": description,
            "buckets": [
                {"window": window, "remaining_fraction": fraction, "reset_time": reset}
                for window, fraction, reset in buckets
            ],
        }
        for name, description, buckets in groups
    ]
    return json.dumps(
        {"status": "SUCCESS", "command": {"name": "usage", "data": {"groups": listed}}}
    )


def parsed(text: str) -> Usage:
    usage = quota.parse_usage(text)
    assert usage is not None
    return usage


class ParseTest(unittest.TestCase):
    def test_real_capture(self) -> None:
        usage = parsed(REAL_USAGE)
        self.assertEqual(len(usage.rows), 4)
        self.assertEqual(
            usage.rows[0], UsageRow("Gemini Models", "weekly", 80, "2026-11-25T07:03:14Z")
        )
        buckets = usage.buckets()
        self.assertEqual(
            {key: bucket.pct for key, bucket in buckets.items()},
            {"gw": 80, "g5": 30, "cw": 100, "c5": 100},
        )
        self.assertEqual(buckets["g5"].reset, "2026-11-18T12:03:14Z")

    def test_each_group_names_the_models_that_share_its_limits(self) -> None:
        self.assertEqual(
            parsed(REAL_USAGE).members,
            {"gemini": ("Gemini 3.8 Flash",), "claude": CLAUDE_MODELS},
        )

    def test_percentages_round_to_the_nearest_whole_number(self) -> None:
        text = usage_json(
            ("Gemini Models", "", [("weekly", 0.7994889, "t"), ("5h", 0.125, "t")]),
            ("Claude and GPT models", "", [("weekly", 0.004, "t"), ("5h", 1, "t")]),
        )
        pct = {key: bucket.pct for key, bucket in parsed(text).buckets().items()}
        self.assertEqual(pct, {"gw": 80, "g5": 13, "cw": 0, "c5": 100})

    def test_anything_but_a_usage_report_is_not_one(self) -> None:
        error = '{"status": "ERROR", "response": "", "error": "/usage failed: no network"}'
        for text in ("", "not json", "[]", "{}", '{"command": {"data": {"groups": []}}}', error):
            self.assertIsNone(quota.parse_usage(text), text)

    def test_missing_buckets_stay_unknown(self) -> None:
        usage = parsed(usage_json(("Gemini Models", "", [("weekly", 0.4, "t")])))
        buckets = usage.buckets()
        self.assertEqual(buckets["gw"], Bucket(40, "t"))
        self.assertEqual(buckets["c5"], Bucket())

    def test_windows_it_does_not_know_are_left_out(self) -> None:
        usage = parsed(usage_json(("Gemini Models", "", [("monthly", 0.4, "t"), ("5h", 0.9, "u")])))
        self.assertEqual([row.window for row in usage.rows], ["5h"])

    def test_models_are_listed_only_when_agy_says_so(self) -> None:
        usage = parsed(usage_json(("Gemini Models", "Something else entirely", [("5h", 0.9, "t")])))
        self.assertEqual(usage.members, {})

    def test_a_separate_quota_does_not_stand_in_for_its_familys_limits(self) -> None:
        usage = parsed(GEMINI4_USAGE)
        # Every group's limits are still reported row by row ...
        self.assertEqual(
            [(row.group, row.window, row.pct) for row in usage.rows],
            [
                ("Gemini Models", "weekly", 73),
                ("Gemini Models", "5h", 100),
                ("Claude and GPT models", "weekly", 100),
                ("Claude and GPT models", "5h", 100),
                ("Gemini 4 Argon", "weekly", 100),
            ],
        )
        # ... but the Argon group's full weekly allowance must not hide the 73% the Gemini
        # models actually have left.
        pct = {key: bucket.pct for key, bucket in usage.buckets().items()}
        self.assertEqual(pct, {"gw": 73, "g5": 100, "cw": 100, "c5": 100})

    def test_the_models_of_an_account_with_gemini_4_are_listed(self) -> None:
        self.assertEqual(
            parsed(GEMINI4_USAGE).members,
            {
                "gemini": (
                    "Gemini 4 Neon",
                    "Gemini 4 Hydrogen",
                    "Orchestrator (Neon)",
                    "Gemini 3.8 Flash",
                ),
                "claude": ("Claude Opus 5.5", "Claude Sonnet 5.5", "GPT-OSS 120B"),
            },
        )

    def test_without_any_model_list_every_group_of_a_family_counts(self) -> None:
        # Nothing says which group is the shared one, so the last one named wins, as groups
        # have always been read by name alone.
        usage = parsed(
            usage_json(
                ("Gemini Models", "", [("weekly", 0.4, "t")]),
                ("Gemini Extra", "", [("weekly", 0.9, "u")]),
            )
        )
        self.assertEqual(usage.buckets()["gw"], Bucket(90, "u"))

    def test_a_family_with_a_model_list_ignores_the_groups_without_one(self) -> None:
        usage = parsed(
            usage_json(
                ("Gemini Extra", "", [("weekly", 0.9, "u")]),
                ("Gemini Models", f"{MODELS_INTRO}Gemini 3.8 Flash", [("weekly", 0.4, "t")]),
                ("Gemini Later", "", [("weekly", 0.8, "v")]),
            )
        )
        self.assertEqual(usage.buckets()["gw"], Bucket(40, "t"))


class QuotaJsonTest(unittest.TestCase):
    def test_round_trip_keeps_the_cache_schema(self) -> None:
        usage = parsed(REAL_USAGE)
        ok = AccountQuota("ok", usage.buckets(), usage.members)
        self.assertEqual(list(ok.to_json()), ["gw", "g5", "cw", "c5", "models", "status"])
        self.assertEqual(AccountQuota.from_json(ok.to_json()), ok)
        failed = AccountQuota("error", message="boom")
        self.assertEqual(failed.to_json(), {"status": "error", "msg": "boom"})
        self.assertEqual(AccountQuota.from_json(failed.to_json()), failed)

    def test_the_models_survive_the_cache(self) -> None:
        stored = AccountQuota("ok", members={"claude": CLAUDE_MODELS}).to_json()
        self.assertEqual(stored["models"], {"claude": list(CLAUDE_MODELS)})
        restored = AccountQuota.from_json(json.loads(json.dumps(stored)))
        assert restored is not None
        self.assertEqual(restored.members, {"claude": CLAUDE_MODELS})

    def test_malformed_model_lists_are_dropped(self) -> None:
        malformed: tuple[object, ...] = (
            "x",
            {"gemini": "x"},
            {"gemini": [1]},
            {"other": ["a"]},
            [],
        )
        for models in malformed:
            restored = AccountQuota.from_json({"status": "ok", "models": models})
            assert restored is not None
            self.assertEqual(restored.members, {}, models)

    def test_every_status_survives_a_round_trip(self) -> None:
        self.assertEqual(set(ALL_STATUSES), set(get_args(Status)))
        for status in ALL_STATUSES:
            self.assertEqual(
                AccountQuota.from_json(AccountQuota(status).to_json()), AccountQuota(status)
            )

    def test_invalid_entries_are_rejected(self) -> None:
        invalid: tuple[object, ...] = (None, [], {}, {"status": "weird"}, {"status": 3})
        for bad in invalid:
            self.assertIsNone(AccountQuota.from_json(bad), bad)

    def test_only_inconclusive_outcomes_count_as_failures(self) -> None:
        failed = {status for status in ALL_STATUSES if AccountQuota(status).failed}
        self.assertEqual(failed, {"parse_err", "auth_failed", "timeout", "error"})

    def test_only_the_refusal_of_the_account_itself_counts_as_refused(self) -> None:
        refused = {status for status in ALL_STATUSES if AccountQuota(status).refused}
        # A refused location follows the network, so it is not the account's own refusal.
        self.assertEqual(refused, {"ineligible"})
        # A refusal is a settled answer, never a failure to be retried.
        self.assertFalse(any(AccountQuota(status).failed for status in refused))


class WindowTest(unittest.TestCase):
    def test_each_of_the_four_limits_has_its_key(self) -> None:
        keys = {
            (family, window): bucket_key(family, window)
            for family in ("gemini", "claude")
            for window in ("weekly", "5h")
        }
        self.assertEqual(
            keys,
            {
                ("gemini", "weekly"): "gw",
                ("gemini", "5h"): "g5",
                ("claude", "weekly"): "cw",
                ("claude", "5h"): "c5",
            },
        )
        self.assertEqual(set(keys.values()), set(quota.BUCKET_KEYS))

    def test_a_reset_time_is_the_moment_it_names(self) -> None:
        moment = datetime(2026, 12, 7, 16, 41, 44, tzinfo=timezone.utc).timestamp()
        self.assertEqual(reset_epoch("2026-12-07T16:41:44Z"), moment)
        self.assertEqual(reset_epoch("2026-12-07T16:41:44+00:00"), moment)
        self.assertEqual(reset_epoch("2026-12-08T00:41:44+08:00"), moment)
        self.assertEqual(reset_epoch("1970-01-01T00:00:00Z"), 0.0)

    def test_text_that_names_no_moment_is_none(self) -> None:
        for text in ("", "soon", "2026-12-07", "2026-12-07T16:41:44"):
            self.assertIsNone(reset_epoch(text), text)

    def test_bucket_pct_reads_the_figure_until_its_reset_has_passed(self) -> None:
        reset = "2026-12-07T16:41:44Z"
        moment = reset_epoch(reset)
        assert moment is not None
        bucket = Bucket(30, reset)
        self.assertEqual(bucket_pct(bucket, moment - 1), 30)
        self.assertEqual(bucket_pct(bucket, moment), 100)
        self.assertEqual(bucket_pct(bucket, moment + 1), 100)

    def test_bucket_pct_keeps_unknown_figures_and_unreadable_resets_as_measured(self) -> None:
        self.assertEqual(bucket_pct(None, 0.0), -1)
        self.assertEqual(bucket_pct(Bucket(-1, "1970-01-01T00:00:00Z"), 1_800_000_000.0), -1)
        self.assertEqual(bucket_pct(Bucket(40, ""), 1_800_000_000.0), 40)
        self.assertEqual(bucket_pct(Bucket(40, "soon"), 1_800_000_000.0), 40)


if __name__ == "__main__":
    unittest.main()
