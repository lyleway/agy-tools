"""What a usage report adds up to."""

from __future__ import annotations

import unittest
from datetime import date, datetime, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from agylib.stats_ledger import Ledger
from agylib.stats_query import Period, Query, Source
from agylib.stats_rates import Prices, Rate
from agylib.stats_records import ModelName
from agylib.stats_scan import BUCKET_MS
from agylib.stats_totals import RECENT_DAYS, AccountUsage
from agylib.stats_usage import Usage
from tests.stats_report_fixture import (
    EAST,
    INDIA,
    NEON,
    SONNET,
    TODAY,
    UTC,
    bucket_at,
    days_ago,
    entry_of,
    ledger_of,
    report,
    report_at,
    row,
)


def _new_york() -> tzinfo | None:
    """New York's clocks, which change twice a year; None where the machine has no tz database."""
    try:
        return ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError:
        return None


def _quarter(month: int, day: int, hour: int, minute: int) -> int:
    """The quarter of an hour (as the ledger numbers them) that holds a moment of 2026 in UTC."""
    return int(datetime(2026, month, day, hour, minute, tzinfo=UTC).timestamp() * 1000) // BUCKET_MS


class DaysTest(unittest.TestCase):
    def test_a_request_belongs_to_the_day_it_was_made_on_in_the_readers_zone(self) -> None:
        late = bucket_at(date(2026, 12, 17), 23, 45, UTC)  # 07:45 on the 18th in the east
        result = report(ledger_of(row(late)), zone=EAST)
        self.assertEqual(list(result.overview.daily_tokens), [date(2026, 12, 18)])
        result = report(ledger_of(row(late)), zone=UTC)
        self.assertEqual(list(result.overview.daily_tokens), [date(2026, 12, 17)])

    def test_a_zone_of_half_an_hour_still_puts_every_quarter_on_one_day(self) -> None:
        # Midnight in India is 18:30 UTC: the quarter before it is the 17th, the one after the 18th.
        before = bucket_at(date(2026, 12, 18), 0, 0, INDIA) - 1
        after = before + 1
        result = report(ledger_of(row(before), row(after)), zone=INDIA)
        self.assertEqual(
            sorted(result.overview.daily_tokens), [date(2026, 12, 17), date(2026, 12, 18)]
        )

    def test_a_day_the_clocks_change_on_is_still_one_day(self) -> None:
        zone = _new_york()
        if zone is None:
            self.skipTest("this machine has no time zone database")
        # 8 March: the clocks jump from 02:00 to 03:00. 1 November: 01:00 to 02:00 comes twice.
        spring = [
            _quarter(3, 8, 5, 0),  # 00:00 EST, the first quarter of the 8th
            _quarter(3, 8, 6, 45),  # 01:45 EST, the last one before the jump
            _quarter(3, 8, 7, 0),  # 03:00 EDT, the first one after it
            _quarter(3, 9, 3, 45),  # 23:45 EDT, the last quarter of the 8th
        ]
        fall = [
            _quarter(11, 1, 4, 0),  # 00:00 EDT, the first quarter of the 1st
            _quarter(11, 1, 5, 30),  # 01:30 EDT
            _quarter(11, 1, 6, 30),  # 01:30 EST, the same hour on the clock again
            _quarter(11, 2, 4, 45),  # 23:45 EST, the last quarter of the 1st
        ]
        neighbours = {
            date(2026, 3, 7): _quarter(3, 8, 4, 45),  # 23:45 EST
            date(2026, 3, 9): _quarter(3, 9, 4, 0),  # 00:00 EDT
            date(2026, 10, 31): _quarter(11, 1, 3, 45),  # 23:45 EDT
            date(2026, 11, 2): _quarter(11, 2, 5, 0),  # 00:00 EST
        }
        rows = [row(bucket) for bucket in (*spring, *fall, *neighbours.values())]
        daily = report(ledger_of(*rows), zone=zone).overview.daily_tokens
        one_request = Usage(requests=1, input=10, output=20, cache_read=30).tokens
        self.assertEqual(
            daily,
            {
                date(2026, 3, 8): 4 * one_request,
                date(2026, 11, 1): 4 * one_request,
                **dict.fromkeys(neighbours, one_request),
            },
        )

    def test_no_zone_means_the_machines_own(self) -> None:
        moment = datetime(2026, 12, 18, 10, 0)
        bucket = int(moment.timestamp() * 1000) // BUCKET_MS
        result = report(ledger_of(row(bucket)), zone=None)
        self.assertEqual(list(result.overview.daily_tokens), [date(2026, 12, 18)])


class PeriodTest(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = ledger_of(*(row(bucket_at(days_ago(back)), requests=1) for back in range(40)))

    def requests(self, period: Period) -> int:
        return report(self.ledger, Query(period=period)).usage.requests

    def test_each_period_reaches_back_whole_days_from_today(self) -> None:
        self.assertEqual(self.requests(Period.TODAY), 1)
        self.assertEqual(self.requests(Period.WEEK), 7)
        self.assertEqual(self.requests(Period.MONTH), 30)
        self.assertEqual(self.requests(Period.ALL), 40)

    def test_the_first_day_of_the_period_is_reported(self) -> None:
        for period, back in ((Period.TODAY, 0), (Period.WEEK, 6), (Period.MONTH, 29)):
            with self.subTest(period):
                self.assertEqual(report(self.ledger, Query(period=period)).since, days_ago(back))
        self.assertIsNone(report(self.ledger, Query(period=Period.ALL)).since)

    def test_the_overview_does_not_depend_on_the_period(self) -> None:
        week = report(self.ledger, Query(period=Period.WEEK)).overview
        everything = report(self.ledger, Query(period=Period.ALL)).overview
        self.assertEqual(week, everything)
        self.assertEqual(week.everything.requests, 40)


class UsageTest(unittest.TestCase):
    def test_tokens_are_what_was_sent_and_what_came_back_and_thinking_is_part_of_it(self) -> None:
        usage = Usage(2, 10, 20, 30, 5)
        self.assertEqual(usage.tokens, 60)
        self.assertEqual(usage + usage, Usage(4, 20, 40, 60, 10))

    def test_the_cache_hit_is_the_share_of_what_was_sent_that_came_from_the_cache(self) -> None:
        self.assertEqual(Usage(1, 10, 99, 30).cache_hit, 0.75)
        self.assertEqual(Usage(1, 0, 5, 7).cache_hit, 1.0)
        self.assertIsNone(Usage(1, 0, 5, 0).cache_hit)
        self.assertIsNone(Usage().cache_hit)

    def test_the_wait_and_the_speed_are_averages_over_the_requests_that_were_timed(self) -> None:
        usage = Usage(4, 0, 300, timed=3, wait_ms=12_000, streamed=300, stream_ms=3000)
        self.assertEqual((usage.wait_seconds, usage.speed), (4.0, 100.0))
        self.assertEqual((Usage(5).wait_seconds, Usage(5).speed), (None, None))

    def test_the_timings_add_up_with_the_rest(self) -> None:
        first = Usage(1, timed=1, wait_ms=1000, streamed=10, stream_ms=500)
        second = Usage(2, timed=1, wait_ms=3000, streamed=30, stream_ms=1500)
        self.assertEqual(
            first + second, Usage(3, timed=2, wait_ms=4000, streamed=40, stream_ms=2000)
        )

    def test_the_whole_is_weighted_by_requests_and_tokens_not_an_average_of_averages(self) -> None:
        today = bucket_at(TODAY)
        quick = row(today, requests=1, timed=1, wait_ms=2000, streamed=100, stream_ms=1000)
        slow = row(
            today, model=1405, requests=3, timed=3, wait_ms=12_000, streamed=900, stream_ms=3000
        )
        result = report(ledger_of(quick, slow, models={1532: NEON, 1405: SONNET}))
        waits = {model.label: model.usage for model in result.models}
        neon, sonnet = waits["Gemini 4 Neon"], waits["Claude Sonnet 5.5"]
        self.assertEqual((neon.wait_seconds, neon.speed), (2.0, 100.0))
        self.assertEqual((sonnet.wait_seconds, sonnet.speed), (4.0, 300.0))
        # 14 seconds of waiting over 4 requests; 1,000 tokens in 4 seconds.
        self.assertEqual((result.usage.wait_seconds, result.usage.speed), (3.5, 250.0))

    def test_the_period_adds_up_every_request_in_it(self) -> None:
        ledger = ledger_of(row(bucket_at(TODAY), requests=2), row(bucket_at(TODAY, 15), requests=3))
        self.assertEqual(report(ledger).usage, Usage(5, 20, 40, 60, 10))

    def test_the_same_day_of_two_databases_is_one_day(self) -> None:
        ledger = ledger_of(row(bucket_at(TODAY)))
        ledger.entries["/db/2.db"] = entry_of(row(bucket_at(TODAY)), source="desktop", stamp="s")
        result = report(ledger)
        self.assertEqual(result.usage.requests, 2)
        self.assertEqual(result.overview.active_days, 1)
        self.assertEqual(
            result.by_source, {"cli": Usage(1, 10, 20, 30, 5), "desktop": Usage(1, 10, 20, 30, 5)}
        )


class ModelsTest(unittest.TestCase):
    def test_models_are_listed_by_what_they_took_the_most_first(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532, input=1),
            row(bucket_at(TODAY), model=1405, input=1000),
            models={1532: NEON, 1405: SONNET},
        )
        self.assertEqual(
            [m.label for m in report(ledger).models], ["Claude Sonnet 5.5", "Gemini 4 Neon"]
        )

    def test_one_model_under_two_names_is_one_row_with_the_fuller_name(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532),
            row(bucket_at(TODAY), model=1535),
            models={1532: NEON, 1535: ModelName("Gemini Neon", "gemini-4-neon")},
        )
        (only,) = report(ledger).models
        self.assertEqual((only.label, only.usage.requests), ("Gemini 4 Neon", 2))

    def test_a_model_without_a_name_is_shown_by_its_number_and_apart(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532, input=1000),
            row(bucket_at(TODAY), model=77),
            row(bucket_at(TODAY), model=78),
        )
        labels = [m.label for m in report(ledger).models]
        self.assertEqual(labels, ["Gemini 4 Neon", "未知模型 #77", "未知模型 #78"])

    def test_the_model_filter_keeps_what_matches_the_name_or_the_id_in_any_case(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532),
            row(bucket_at(TODAY), model=1405),
            models={1532: NEON, 1405: SONNET},
        )
        for needle in ("neon", "NEON", "gemini-4", "4 neon"):
            with self.subTest(needle):
                result = report(ledger, Query(model=needle))
                self.assertEqual([m.label for m in result.models], ["Gemini 4 Neon"])
        self.assertEqual(report(ledger, Query(model="sonnet-5-5")).usage.requests, 1)
        self.assertEqual(report(ledger, Query(model="nothing")).models, ())

    def test_the_model_filter_narrows_the_overview_and_the_days_too(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532),
            row(bucket_at(days_ago(3)), model=1405),
            models={1532: NEON, 1405: SONNET},
        )
        overview = report(ledger, Query(model="neon")).overview
        self.assertEqual(overview.everything.requests, 1)
        self.assertEqual(list(overview.daily_tokens), [TODAY])

    def test_the_source_filter_keeps_one_of_agys_two_folders(self) -> None:
        ledger = ledger_of(row(bucket_at(TODAY), input=1), source="cli")
        ledger.entries["/db/2.db"] = entry_of(
            row(bucket_at(TODAY), input=1000), source="desktop", stamp="s"
        )
        self.assertEqual(report(ledger, Query(source=Source.CLI)).usage.input, 1)
        self.assertEqual(report(ledger, Query(source=Source.DESKTOP)).usage.input, 1000)
        self.assertEqual(report(ledger, Query(source=Source.ALL)).usage.input, 1001)


class AccountsTest(unittest.TestCase):
    NOW = datetime(2026, 12, 18, 12, 0, tzinfo=EAST)

    def accounts(self, ledger: Ledger, query: Query | None = None) -> dict[str, AccountUsage]:
        result = report_at(ledger, query, now=self.NOW)
        return {account.account: account for account in result.accounts}

    def test_each_account_has_the_five_hour_seven_thirty_and_all_windows(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY, 11, 0) - 1, model=1532, requests=1),  # in the 20th bucket
            row(bucket_at(TODAY, 11, 0) - 20, model=1532, requests=2),  # just outside 5h
            row(bucket_at(days_ago(6), 23, 0), model=1532, requests=4),  # inside 7d
            row(bucket_at(days_ago(7), 0, 0), model=1532, requests=8),  # outside 7d, in 30d
            row(bucket_at(days_ago(30), 0, 0), model=1532, requests=16),  # only all
        )
        account = self.accounts(ledger)[""].windows
        self.assertEqual(
            [account[name].requests for name in ("5h", "7d", "30d", "all")],
            [1, 1 + 2 + 4, 1 + 2 + 4 + 8, 1 + 2 + 4 + 8 + 16],
        )

    def test_accounts_are_ranked_by_all_time_tokens_and_unattributed_is_last(self) -> None:
        ledger = Ledger(
            {
                "/db/a.db": entry_of(row(bucket_at(TODAY), input=1), account="a@x.com"),
                "/db/b.db": entry_of(row(bucket_at(TODAY), input=100), account="b@x.com"),
                "/db/old.db": entry_of(row(bucket_at(days_ago(40)), input=1_000), account=""),
            },
            {1532: NEON},
        )
        order = [account.account for account in report_at(ledger, now=self.NOW).accounts]
        self.assertEqual(order, ["b@x.com", "a@x.com", ""])

    def test_accounts_follow_source_and_model_filters_and_total_equals_everything(self) -> None:
        ledger = Ledger(
            {
                "/db/1.db": entry_of(
                    row(bucket_at(TODAY), input=10),
                    row(bucket_at(TODAY), model=1405, input=20),
                    source="cli",
                    account="a@x.com",
                ),
                "/db/2.db": entry_of(
                    row(bucket_at(TODAY), input=40),
                    row(bucket_at(days_ago(40)), input=80),
                    source="desktop",
                    account="b@x.com",
                ),
            },
            {1532: NEON, 1405: SONNET},
        )
        result = report_at(ledger, Query(model="neon"), now=self.NOW)
        self.assertEqual(
            {a.account: a.windows["all"].tokens for a in result.accounts},
            {"a@x.com": 60, "b@x.com": 220},
        )
        self.assertEqual(
            result.overview.everything.tokens, sum(a.windows["all"].tokens for a in result.accounts)
        )
        cli_only = report_at(ledger, Query(source=Source.CLI), now=self.NOW)
        self.assertEqual([a.account for a in cli_only.accounts], ["a@x.com"])

    def test_accounts_carry_estimated_cost_in_each_window(self) -> None:
        ledger = Ledger(
            {
                "/db/1.db": entry_of(
                    row(bucket_at(TODAY), input=1_000_000, output=0, cache_read=0, thinking=0),
                    account="a@x.com",
                )
            },
            {1532: NEON},
        )
        account = report_at(
            ledger, prices=Prices({"gemini-4-neon": Rate(2.0, 3.0, 0.5)}), now=self.NOW
        ).accounts[0]
        self.assertEqual(
            [account.costs[name] for name in ("5h", "7d", "30d", "all")],
            [2.0, 2.0, 2.0, 2.0],
        )

    def test_the_five_hour_window_includes_the_twenty_quarter_hour_buckets_up_to_now(self) -> None:
        now_bucket = int(self.NOW.timestamp() * 1000) // BUCKET_MS
        ledger = ledger_of(
            row(now_bucket),
            row(now_bucket - 19),
            row(now_bucket - 20),
        )
        result = report_at(ledger, now=self.NOW)
        self.assertEqual(result.accounts[0].windows["5h"].requests, 2)
        self.assertEqual(result.accounts[0].windows["7d"].requests, 3)


class CostsTest(unittest.TestCase):
    def test_a_priced_model_costs_its_tokens_at_its_rates_per_million(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), input=1_000_000, output=100_000, cache_read=10_000_000)
        )
        result = report(ledger, prices=Prices({}))
        self.assertAlmostEqual(result.costs.spent, 3.0 + 1.5 + 1.5)
        # Ten million cached tokens at 3.00 per million, less what they cost at 0.15.
        self.assertAlmostEqual(result.costs.saved, 28.5)
        self.assertEqual(result.costs.unpriced_requests, 0)
        self.assertAlmostEqual(result.models[0].cost or 0, 6.0)

    def test_a_model_without_a_price_is_counted_as_such_and_adds_nothing(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1537, requests=3),
            row(bucket_at(TODAY), model=1532, requests=1),
            models={
                1532: NEON,
                1537: ModelName("Orchestrator (Neon)", "gemini-pro-orchestrator-neon"),
            },
        )
        result = report(ledger)
        self.assertEqual(result.costs.unpriced_requests, 3)
        priced = {m.label: m.cost for m in result.models}
        self.assertEqual(
            {m.label: m.key for m in result.models},
            {
                "Orchestrator (Neon)": "gemini-pro-orchestrator-neon",
                "Gemini 4 Neon": "gemini-4-neon",
            },
        )
        self.assertIsNone(priced["Orchestrator (Neon)"])
        self.assertIsNotNone(priced["Gemini 4 Neon"])
        self.assertAlmostEqual(result.costs.spent, priced["Gemini 4 Neon"] or 0)

    def test_a_model_the_names_of_which_agy_never_gave_is_unpriced(self) -> None:
        result = report(ledger_of(row(bucket_at(TODAY), model=99)))
        self.assertEqual((result.costs.spent, result.costs.unpriced_requests), (0.0, 1))
        self.assertEqual(result.models[0].key, "")

    def test_a_price_the_user_set_is_used(self) -> None:
        prices = Prices({"gemini-4-neon": Rate(100.0, 100.0, 100.0)})
        ledger = ledger_of(row(bucket_at(TODAY), input=1_000_000, output=0, cache_read=0))
        self.assertAlmostEqual(report(ledger, prices=prices).costs.spent, 100.0)

    def test_each_recent_day_costs_what_its_own_priced_requests_cost(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), input=1_000_000, output=0, cache_read=0),
            row(bucket_at(TODAY), model=99, input=1_000_000, output=0, cache_read=0),
            row(bucket_at(days_ago(2)), input=2_000_000, output=0, cache_read=0),
            row(bucket_at(days_ago(RECENT_DAYS)), input=1_000_000, output=0, cache_read=0),
        )
        for period in (Period.TODAY, Period.ALL):
            with self.subTest(period=period):
                recent = report(ledger, Query(period=period)).recent
                self.assertEqual([round(item.cost, 2) for item in recent[-3:]], [6.0, 0.0, 3.0])
                self.assertAlmostEqual(sum(item.cost for item in recent), 9.0)

    def test_only_the_period_is_priced(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), input=1_000_000, output=0, cache_read=0),
            row(bucket_at(days_ago(20)), input=1_000_000, output=0, cache_read=0),
        )
        self.assertAlmostEqual(report(ledger, Query(period=Period.WEEK)).costs.spent, 3.0)
        self.assertAlmostEqual(report(ledger, Query(period=Period.ALL)).costs.spent, 6.0)


class OverviewTest(unittest.TestCase):
    def test_the_cards_cover_everything_today_this_month_and_this_year(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), requests=1),
            row(bucket_at(date(2026, 12, 2)), requests=2),
            row(bucket_at(date(2026, 12, 3)), requests=4),
            row(bucket_at(date(2026, 3, 1)), requests=8),
            row(bucket_at(date(2025, 12, 31)), requests=16),
        )
        overview = report(ledger).overview
        self.assertEqual(overview.everything.requests, 31)
        self.assertEqual(overview.active_days, 5)
        self.assertEqual(overview.today.requests, 1)
        self.assertEqual((overview.month.requests, overview.month_active_days), (7, 3))
        self.assertEqual((overview.year.requests, overview.year_active_days), (15, 4))

    def test_the_peak_is_the_busiest_day(self) -> None:
        ledger = ledger_of(
            row(bucket_at(days_ago(5)), input=5000),
            row(bucket_at(days_ago(2)), input=100),
        )
        overview = report(ledger).overview
        assert overview.peak is not None
        self.assertEqual(overview.peak, (days_ago(5), 5050))

    def test_a_streak_is_days_in_a_row_and_still_stands_when_today_has_not_begun(self) -> None:
        busy = ledger_of(*(row(bucket_at(days_ago(back))) for back in (0, 1, 2, 5, 6, 7, 8, 9)))
        overview = report(busy).overview
        self.assertEqual((overview.current_streak, overview.longest_streak), (3, 5))
        quiet_today = ledger_of(*(row(bucket_at(days_ago(back))) for back in (1, 2)))
        self.assertEqual(report(quiet_today).overview.current_streak, 2)
        broken = ledger_of(*(row(bucket_at(days_ago(back))) for back in (2, 3)))
        overview = report(broken).overview
        self.assertEqual((overview.current_streak, overview.longest_streak), (0, 2))

    def test_the_recent_days_run_up_to_today_and_a_day_without_use_is_empty(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), requests=2), row(bucket_at(days_ago(3)), requests=5)
        )
        recent = report(ledger).recent
        self.assertEqual(len(recent), RECENT_DAYS)
        self.assertEqual((recent[0].day, recent[-1].day), (days_ago(RECENT_DAYS - 1), TODAY))
        self.assertEqual([item.usage.requests for item in recent[-5:]], [0, 5, 0, 0, 2])

    def test_with_nothing_read_everything_is_empty(self) -> None:
        result = report(Ledger())
        self.assertEqual(result.usage, Usage())
        self.assertEqual((result.models, result.by_source), ((), {}))
        self.assertIsNone(result.overview.peak)
        self.assertEqual((result.overview.current_streak, result.overview.longest_streak), (0, 0))
        self.assertEqual(result.costs.spent, 0.0)


class CoverageTest(unittest.TestCase):
    def test_it_counts_databases_those_not_understood_and_records_not_read(self) -> None:
        ledger = ledger_of(row(bucket_at(TODAY)))
        ledger.entries["/db/odd.db"] = entry_of(source="cli", stamp="s", readable=False)
        ledger.entries["/db/torn.db"] = entry_of(
            row(bucket_at(TODAY)), source="cli", stamp="s", damaged=3
        )
        coverage = report(ledger).coverage
        self.assertEqual((coverage.databases, coverage.unrecognized, coverage.damaged), (3, 1, 3))


if __name__ == "__main__":
    unittest.main()
