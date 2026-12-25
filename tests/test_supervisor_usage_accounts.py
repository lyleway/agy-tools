"""The supervisor records which account ran each conversation, at launch and across swaps."""

from __future__ import annotations

import unittest
from collections.abc import Mapping
from datetime import date, datetime

from agylib.stats_json import report_json
from agylib.stats_ledger import Ledger
from agylib.stats_query import Period, Query
from agylib.stats_rates import Prices
from agylib.stats_refresh import Root, StatsSettings, refresh
from agylib.stats_totals import build_report
from agylib.usage_accounts import AccountJournal
from tests.scenario import CONVERSATION, Scenario, swap_event
from tests.stats_fixture import call, database_of_calls

A, B = "a@x.com", "b@x.com"


class UsageAccountsTest(unittest.TestCase):
    def test_a_resumed_conversation_is_recorded_before_agy_starts(self) -> None:
        s = Scenario(self, [{"exit_after": 0.2}])
        self.assertEqual(s.run([f"--conversation={CONVERSATION}"])[0], 0)
        spans = AccountJournal(s.usage_accounts.path).index().spans(CONVERSATION)
        self.assertEqual([span.account for span in spans], [A])
        self.assertGreater(spans[0].started_ms, 0)

    def test_a_new_conversation_is_bound_from_its_first_event_and_a_swap_adds_a_span(self) -> None:
        s = Scenario(self, [{"events": [swap_event(B)]}, {"exit_after": 0.2}])
        s.run()
        spans = AccountJournal(s.usage_accounts.path).index().spans(CONVERSATION)
        self.assertEqual([span.account for span in spans], [A, B])
        self.assertLess(spans[0].started_ms, spans[1].started_ms)

    def test_a_live_status_payload_binds_a_new_conversation_early(self) -> None:
        payload = {
            "conversation_id": "conv-live-1",
            "email": A,
            "quota": {},
        }
        s = Scenario(
            self,
            [{"status_payload": payload, "exit_after": 0.3}],
            live=True,
        )
        s.run()
        spans = AccountJournal(s.usage_accounts.path).index().spans("conv-live-1")
        self.assertEqual([span.account for span in spans], [A])


class EndToEndAttributionTest(unittest.TestCase):
    def test_a_swapped_session_reaches_the_report_as_two_account_rows(self) -> None:
        s = Scenario(self, [{"events": [swap_event(B)]}, {"exit_after": 0.2}])
        s.run()
        spans = AccountJournal(s.usage_accounts.path).index().spans(CONVERSATION)
        self.assertEqual([span.account for span in spans], [A, B])
        folder = s.tmp / "conversations"
        database_of_calls(
            folder / f"{CONVERSATION}.db",
            [
                call(spans[0].started_ms + 1, input=10, output=0, cache_read=0),
                call(spans[1].started_ms + 1, input=100, output=0, cache_read=0),
            ],
        )
        settings = StatsSettings(
            roots=(Root("cli", folder),),
            ledger_file=s.tmp / "usage-stats.json",
            lock_file=s.tmp / "usage-stats.lock",
            rates_file=s.tmp / "usage-rates.json",
            accounts_file=s.usage_accounts.path,
        )
        ledger = Ledger()
        self.assertEqual(refresh(settings, ledger).pending, 0)
        report = build_report(
            ledger,
            Query(period=Period.ALL),
            Prices({}),
            today=date.today(),
            now=datetime.now(),
        )
        self.assertEqual(
            [(row.account, row.windows["all"].tokens) for row in report.accounts],
            [(B, 100), (A, 10)],
        )
        data = report_json(report, Prices({}), 0)
        raw = data["accounts"]
        assert isinstance(raw, list)
        accounts: list[Mapping[str, object]] = raw
        totals = []
        for row in accounts:
            windows = row["windows"]
            assert isinstance(windows, dict)
            all_time = windows["all"]
            assert isinstance(all_time, dict)
            totals.append((row["account"], all_time["tokens"]))
        self.assertEqual(totals, [(B, 100), (A, 10)])
