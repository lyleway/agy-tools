"""The usage report as JSON."""

from __future__ import annotations

import json
import unittest

from agylib.stats_json import report_json
from agylib.stats_ledger import Entry
from agylib.stats_query import Period, Query, Source
from agylib.stats_rates import SNAPSHOT_DATE, Prices, Rate
from agylib.stats_records import ModelName
from tests.stats_report_fixture import TODAY, bucket_at, days_ago, ledger_of, report, row

ALPHA = ModelName("Alpha Test", "alpha-test")
PRICES = Prices({"alpha-test": Rate(1.0, 2.0, 0.5)}, ignored=("odd",))


def document(*, pending: int = 0, query: Query | None = None) -> dict[str, object]:
    ledger = ledger_of(
        row(bucket_at(TODAY), requests=10, input=1_000_000, output=200_000, cache_read=9_000_000),
        row(bucket_at(days_ago(40)), requests=2, input=5, output=5, cache_read=0),
        models={1532: ALPHA},
    )
    ledger.entries["/db/2.db"] = Entry("desktop", "s", (), 3, readable=False)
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
