"""The made-up usage data the desktop usage panel is built and tested on, written by the real code.

The report is what `agy-core stats --all-periods` says about a ledger of a hundred days of
invented use, and the cases are what the report's own number formats say about edge values, so the
panel's copies of both cannot drift from the core. `tests/test_usage_sample.py` fails when they
do; `python -m tests.usage_sample` writes them again.

[INPUT]
- agylib.stats_format::count, money, percent, seconds, speed, tokens (POS: 用量报告的数字格式)
- agylib.stats_json::periods_json (POS: 用量报告的机器可读形式)
- tests.stats_report_fixture::EAST, TODAY, bucket_at, days_ago, row (POS: 用量报告测试用的账本)
[OUTPUT]
- sample_reports: 一百天虚构用量的四份报告（JSON 对象）
- format_cases: 数字写法在边界值上的写法
- SAMPLE_REPORTS / FORMAT_CASES: 两份样本在桌面应用里的位置
[POS] 桌面用量面板的样本数据。全部虚构、可重复生成，不含任何真实用量。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from unittest import mock

from agylib import stats_json
from agylib.stats_format import count, money, percent, seconds, speed, tokens
from agylib.stats_json import periods_json
from agylib.stats_ledger import Entry, Ledger
from agylib.stats_query import Query
from agylib.stats_rates import Prices, Rate
from agylib.stats_records import ModelName
from agylib.stats_scan import AccountRows, Row
from tests.stats_report_fixture import EAST, TODAY, bucket_at, days_ago, row

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=EAST)
_ACCOUNTS = ("work@example.com", "personal@example.com", "")

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_REPORTS = ROOT / "desktop" / "src" / "bridge" / "usage.sample.json"
FORMAT_CASES = ROOT / "desktop" / "src" / "domain" / "usageFormat.cases.json"

_DAYS = 100
_MODELS = {
    1: ModelName("Gemini 4 Neon", "gemini-4-neon"),
    2: ModelName("Gemini 4 Carbon", "gemini-4-carbon"),
    3: ModelName("Claude Sonnet 5.5", "claude-sonnet-5-5"),
}
_PRICES = Prices(
    {
        "gemini-4-neon": Rate(1.25, 10.0, 0.31),
        "gemini-4-carbon": Rate(0.3, 2.5, 0.075),
        "claude-sonnet-5-5": Rate(3.0, 15.0, 0.3),
    }
)
# How much of a day's use each model takes, out of ten.
_WEIGHTS = {1: 5, 2: 3, 3: 2}


class _Dice:
    """A small repeatable run of numbers, the same on every machine and every Python."""

    def __init__(self, seed: int) -> None:
        self._state = seed

    def _next(self) -> int:
        self._state = (self._state * 1_103_515_245 + 12_345) % 2_147_483_648
        return self._state >> 8

    def below(self, limit: int) -> int:
        """A number from 0 up to `limit`, drawn in three steps so that big limits work too."""
        return ((self._next() << 46) | (self._next() << 23) | self._next()) % limit


def _rows() -> list[Row]:
    dice = _Dice(2026)
    rows: list[Row] = []
    for back in range(_DAYS):
        day = days_ago(back)
        # Weekends are quiet, now and then a day is skipped, and one in a while is huge.
        if day.weekday() >= 5 and dice.below(3):
            continue
        if dice.below(9) == 0:
            continue
        requests = 20 + dice.below(180) + (700 if dice.below(40) == 0 else 0)
        for model, weight in _WEIGHTS.items():
            share = max(1, requests * weight // 10)
            timed = share * 9 // 10
            rows.append(
                row(
                    bucket_at(day, 9 + dice.below(10)),
                    model=model,
                    requests=share,
                    input=share * (3_000 + dice.below(20_000)),
                    output=share * (400 + dice.below(2_000)),
                    cache_read=share * (80_000 + dice.below(500_000)),
                    thinking=share * dice.below(300),
                    timed=timed,
                    wait_ms=timed * (1_500 + dice.below(5_000)),
                    streamed=timed * 900,
                    stream_ms=timed * (9_000 + dice.below(9_000)),
                )
            )
    return rows


def sample_reports() -> dict[str, dict[str, object]]:
    rows = _rows()
    split: dict[str, list[Row]] = {account: [] for account in _ACCOUNTS}
    for index, item in enumerate(rows):
        split[_ACCOUNTS[index % len(_ACCOUNTS)]].append(item)
    ledger = Ledger(
        {
            "/db/1.db": Entry(
                "cli",
                "stamp",
                "attr-1",
                (
                    AccountRows("work@example.com", tuple(split["work@example.com"])),
                    AccountRows("personal@example.com", tuple(split["personal@example.com"])),
                    AccountRows("", tuple(split[""])),
                ),
                0,
                readable=True,
            ),
            "/db/2.db": Entry("desktop", "stamp", "attr-2", (), 0, readable=True),
        },
        dict(_MODELS),
    )
    # The price list is dated by the day it was made, which is not part of what is sampled.
    with (
        mock.patch.object(stats_json, "SNAPSHOT_DATE", "2026-12-01"),
        mock.patch.object(stats_json, "SNAPSHOT_SOURCE", "models.dev"),
    ):
        return periods_json(ledger, Query(), _PRICES, 0, TODAY, zone=EAST, now=NOW)


def format_cases() -> dict[str, list[list[object]]]:
    """For each format, `[input, what the report writes]` pairs, halves and borders included."""
    # fmt: off
    tokens_in = [
        0, 1, 999, 3_412, 9_999, 10_000, 10_049, 10_050, 10_051, 12_500, 18_500, 37_500, 99_999,
        123_456, 999_949, 999_950, 1_000_000, 2_350_000, 9_999_499, 9_999_500, 12_344_500,
        12_345_000, 12_345_499, 12_345_500, 12_346_000, 99_999_499, 99_999_500, 99_999_999,
        100_000_000, 112_500_000, 137_500_000, 162_500_000, 187_500_000, 325_000_000,
        3_250_000_000, 123_456_789_012, 999_999_999_999_999,
    ]
    money_in: list[float] = [
        0, -1, 0.004, 0.00499999, 0.005, 0.125, 0.375, 0.42, 12.5, 1234.5, 9999.994, 9999.995,
        10_000, 12_344.5, 12_345.5, 12_345.6, 1_234_567.5,
    ]
    shares: list[float | None] = [
        None, 0, 0.005, 0.125, 0.375, 0.625, 0.875, 0.945, 0.9449999, 0.974, 1, 0.995, 0.015,
    ]
    spans: list[float | None] = [
        None, 0, 0.04, 0.25, 0.75, 1.25, 4.2, 99.94, 99.96, 100.4, 100.5, 101.5, 1234.56,
    ]
    rates: list[float | None] = [None, 0, 0.25, 2.25, 9.54, 9.96, 84.4, 84.5, 85.5, 1234.6]
    # fmt: on
    # Beside the borders, numbers of every size, drawn the same way each time.
    dice = _Dice(7)
    tokens_in += [dice.below(10 ** (3 + dice.below(10))) for _ in range(200)]
    money_in += [dice.below(10**7) / 100 for _ in range(80)]
    shares += [dice.below(1001) / 1000 for _ in range(60)]
    spans += [dice.below(20_000) / 100 for _ in range(60)]
    rates += [dice.below(30_000) / 100 for _ in range(60)]
    return {
        "count": [[number, count(number)] for number in (0, 7, 999, 1_000, 12_425, 1_234_567)],
        "tokens": [[number, tokens(number)] for number in tokens_in],
        "money": [[amount, money(amount)] for amount in money_in],
        "percent": [[share, percent(share)] for share in shares],
        "seconds": [[span, seconds(span)] for span in spans],
        "speed": [[rate, speed(rate)] for rate in rates],
    }


def _write(path: Path, document: object) -> None:
    path.write_text(json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    _write(SAMPLE_REPORTS, sample_reports())
    _write(FORMAT_CASES, format_cases())
