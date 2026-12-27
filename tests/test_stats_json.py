"""The usage report as JSON."""

from __future__ import annotations

import json
import unittest
from datetime import datetime

from agylib.stats_json import periods_json, report_json
from agylib.stats_ledger import Ledger
from agylib.stats_query import Period, Query, Source
from agylib.stats_rates import SNAPSHOT_DATE, Prices, Rate
from agylib.stats_records import ModelName
from tests.stats_report_fixture import (
    EAST,
    TODAY,
    bucket_at,
    days_ago,
    entry_of,
    ledger_of,
    report,
    report_at,
    row,
)

ALPHA = ModelName("Alpha Test", "alpha-test")
PRICES = Prices({"alpha-test": Rate(1.0, 2.0, 0.5)}, ignored=("odd",))


def document(
    *, pending: int = 0, query: Query | None = None, ledger: Ledger | None = None
) -> dict[str, object]:
    if ledger is None:
        ledger = ledger_of(
            row(
                bucket_at(TODAY), requests=10, input=1_000_000, output=200_000, cache_read=9_000_000
            ),
            row(bucket_at(days_ago(40)), requests=2, input=5, output=5, cache_read=0),
            models={1532: ALPHA},
        )
    ledger.entries["/db/2.db"] = entry_of(source="desktop", stamp="s", damaged=3, readable=False)
    return report_json(report(ledger, query, prices=PRICES), PRICES, pending)


def section(parent: dict[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert isinstance(value, dict)
    return value


class ReportJsonTest(unittest.TestCase):
    def test_it_is_plain_json_that_survives_a_round_trip(self) -> None:
        data = document()
        self.assertEqual(json.loads(json.dumps(data)), data)

    def test_it_says_which_report_it_is(self) -> None:
        data = document(query=Query(period=Period.MONTH, source=Source.CLI, model="alpha"))
        self.assertEqual(data["period"], "30d")
        self.assertEqual(data["today"], "2026-12-18")
        self.assertEqual(data["since"], "2026-11-19")
        self.assertEqual(data["filters"], {"source": "cli", "model": "alpha"})
        self.assertIsNone(document(query=Query(period=Period.ALL))["since"])

    def test_the_usage_is_what_the_text_report_shows(self) -> None:
        usage = section(document(), "usage")
        self.assertEqual(usage["requests"], 10)
        self.assertEqual(usage["tokens"], 10_200_000)
        self.assertEqual(usage["cache_hit"], 0.9)

    def test_the_averages_of_the_timing_are_given_where_requests_were_timed_and_none_elsewhere(
        self,
    ) -> None:
        self.assertEqual(
            (
                section(document(), "usage")["first_text_wait_seconds"],
                section(document(), "usage")["tokens_per_second"],
            ),
            (None, None),
        )
        timed = row(
            bucket_at(TODAY), requests=10, timed=8, wait_ms=32_000, streamed=4000, stream_ms=40_000
        )
        data = report_json(report(ledger_of(timed, models={1532: ALPHA})), PRICES, 0)
        usage = section(data, "usage")
        self.assertEqual(
            (usage["first_text_wait_seconds"], usage["tokens_per_second"]), (4.0, 100.0)
        )

    def test_the_cost_says_what_it_is_made_of(self) -> None:
        cost = section(document(), "cost")
        self.assertAlmostEqual(float(str(cost["estimated"])), 5.9)
        self.assertAlmostEqual(float(str(cost["cache_saved"])), 4.5)
        self.assertEqual(cost["unpriced_requests"], 0)
        self.assertEqual(
            (cost["currency"], cost["prices_source"], cost["prices_date"]),
            ("USD", "models.dev", SNAPSHOT_DATE),
        )
        self.assertEqual(cost["custom_prices_ignored"], ["odd"])

    def test_a_model_without_a_price_has_no_cost_rather_than_zero(self) -> None:
        ledger = ledger_of(row(bucket_at(TODAY)), models={1532: ModelName("Mystery", "")})
        data = report_json(report(ledger), Prices({}), 0)
        models = data["models"]
        assert isinstance(models, list)
        self.assertIsNone(models[0]["cost"])

    def test_models_come_with_their_usage_and_cost(self) -> None:
        models = document()["models"]
        assert isinstance(models, list)
        (alpha,) = models
        self.assertEqual(
            (alpha["id"], alpha["label"], alpha["requests"], alpha["tokens"]),
            ("alpha-test", "Alpha Test", 10, 10_200_000),
        )
        self.assertAlmostEqual(alpha["cost"], 5.9)

    def test_the_last_days_and_the_whole_history_are_given_by_date(self) -> None:
        data = document()
        recent = data["recent_days"]
        assert isinstance(recent, list)
        self.assertEqual((recent[0]["date"], recent[-1]["date"]), ("2026-12-05", "2026-12-18"))
        self.assertEqual(recent[-1]["requests"], 10)
        self.assertAlmostEqual(recent[-1]["cost"], 5.9)
        self.assertEqual(recent[0]["cost"], 0.0)
        daily = section(section(data, "overview"), "daily_tokens")
        self.assertEqual(daily, {"2026-11-08": 10, "2026-12-18": 10_200_000})

    def test_the_overview_gives_the_streaks_and_the_busiest_day(self) -> None:
        overview = section(document(), "overview")
        self.assertEqual(overview["active_days"], 2)
        self.assertEqual((overview["current_streak"], overview["longest_streak"]), (1, 1))
        self.assertEqual(overview["peak"], {"date": "2026-12-18", "tokens": 10_200_000})

    def test_what_could_not_be_counted_is_part_of_the_answer(self) -> None:
        coverage = section(document(pending=4), "coverage")
        self.assertEqual(coverage, {"databases": 2, "unrecognized": 1, "damaged": 3, "pending": 4})

    def test_a_ledger_with_nothing_has_no_peak_and_no_days(self) -> None:
        data = report_json(report(ledger_of()), Prices({}), 0)
        overview = section(data, "overview")
        self.assertEqual((overview["peak"], overview["daily_tokens"]), (None, {}))


class QuotaEstimateJsonTest(unittest.TestCase):
    def test_the_experimental_estimate_is_given_with_its_formula_ranges_and_uncalibrated_models(
        self,
    ) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532, input=1_000, output=100, cache_read=9_000),
            models={1532: ModelName("Gemini 4 Neon", "gemini-4-neon")},
        )
        quota = document(ledger=ledger)["quota_estimates"]
        assert isinstance(quota, dict)
        self.assertEqual(
            (quota["experimental"], quota["plan"], quota["samples"], quota["source"]),
            (True, "Google AI Pro", 8, "built-in"),
        )
        self.assertEqual((quota["beta"], quota["gamma"]), (5.8, 0.0375))
        self.assertEqual(quota["uncalibrated"], [])
        models = quota["models"]
        assert isinstance(models, list)
        self.assertEqual([model["id"] for model in models], ["gemini-4-neon", "gemini-4-helium"])
        neon = models[0]
        self.assertEqual((neon["label"], neon["weight"]), ("Gemini 4 Neon", 1.0))
        self.assertEqual(list(neon["windows"]), ["5h", "week", "month"])
        self.assertEqual(neon["windows"]["5h"]["units"], 9_655_969)
        self.assertEqual(neon["windows"]["5h"]["units_low"], 9_000_909)
        self.assertEqual(neon["windows"]["5h"]["units_high"], 10_583_507)
        self.assertIsNotNone(neon["windows"]["5h"]["raw"])
        self.assertEqual(models[1]["weight"], 0.49)
        self.assertIsNone(models[1]["windows"]["5h"]["raw"])


class PeriodsJsonTest(unittest.TestCase):
    LEDGER = ledger_of(
        row(bucket_at(TODAY), requests=10),
        row(bucket_at(days_ago(3)), requests=4),
        row(bucket_at(days_ago(20)), requests=2),
        row(bucket_at(days_ago(100)), requests=1),
        models={1532: ALPHA},
    )

    def periods(self, query: Query | None = None) -> dict[str, dict[str, object]]:
        return periods_json(self.LEDGER, query or Query(), PRICES, 3, TODAY, zone=EAST)

    def test_accounts_are_given_with_every_window_and_cost(self) -> None:
        ledger = Ledger(
            {
                "/db/a.db": entry_of(
                    row(bucket_at(TODAY), input=1_000_000, output=0, cache_read=0, thinking=0),
                    account="a@x.com",
                )
            },
            {1532: ALPHA},
        )
        now = datetime(2026, 12, 18, 12, 0, tzinfo=EAST)
        report_ = report_at(ledger, prices=PRICES, now=now)
        data = report_json(report_, PRICES, 0)
        accounts = data["accounts"]
        assert isinstance(accounts, list)
        (alpha,) = accounts
        self.assertEqual(alpha["account"], "a@x.com")
        self.assertEqual(list(alpha["windows"]), ["5h", "7d", "30d", "all"])
        self.assertEqual(alpha["windows"]["5h"]["tokens"], 1_000_000)
        self.assertEqual(alpha["windows"]["5h"]["cost"], 1.0)
        self.assertEqual(alpha["windows"]["all"]["requests"], 1)

    def test_every_period_is_reported_under_its_own_name(self) -> None:
        data = self.periods()
        self.assertEqual(list(data), ["today", "7d", "30d", "all"])
        for name, one in data.items():
            with self.subTest(name):
                self.assertEqual(one["period"], name)

    def test_each_period_is_the_report_that_period_alone_would_give(self) -> None:
        data = self.periods()
        for period in Period:
            with self.subTest(period):
                alone = report(self.LEDGER, Query(period=period), prices=PRICES)
                self.assertEqual(data[period.value], report_json(alone, PRICES, 3))

    def test_the_periods_count_what_they_name(self) -> None:
        requests = {name: section(one, "usage")["requests"] for name, one in self.periods().items()}
        self.assertEqual(requests, {"today": 10, "7d": 14, "30d": 16, "all": 17})

    def test_the_filters_hold_for_every_period_and_the_period_asked_for_is_ignored(self) -> None:
        data = self.periods(Query(period=Period.MONTH, model="no-such-model"))
        self.assertEqual([section(one, "usage")["requests"] for one in data.values()], [0] * 4)
        self.assertEqual({one["period"] for one in data.values()}, {p.value for p in Period})
