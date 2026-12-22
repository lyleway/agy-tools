"""The desktop usage panel's sample files say what the core says now."""

from __future__ import annotations

import json
import unittest
from datetime import date
from pathlib import Path

from tests.stats_report_fixture import TODAY
from tests.usage_sample import FORMAT_CASES, SAMPLE_REPORTS, format_cases, sample_reports

_HOW_TO_FIX = "the core changed; run `python -m tests.usage_sample` and look at the desktop diff"


def _saved(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _round_trip(document: object) -> object:
    return json.loads(json.dumps(document))


class UsageSampleTest(unittest.TestCase):
    def test_the_sample_reports_are_what_the_core_writes_for_the_same_ledger(self) -> None:
        self.assertTrue(_saved(SAMPLE_REPORTS) == _round_trip(sample_reports()), _HOW_TO_FIX)

    def test_the_format_cases_are_what_the_report_formats_write(self) -> None:
        self.assertTrue(_saved(FORMAT_CASES) == _round_trip(format_cases()), _HOW_TO_FIX)

    def test_the_sample_spans_every_period_and_enough_days_to_draw_by_the_week(self) -> None:
        reports = _saved(SAMPLE_REPORTS)
        assert isinstance(reports, dict)
        self.assertEqual(list(reports), ["today", "7d", "30d", "all"])
        daily = reports["all"]["overview"]["daily_tokens"]
        history_days = (TODAY - date.fromisoformat(min(daily))).days + 1
        self.assertGreater(history_days, 60)
