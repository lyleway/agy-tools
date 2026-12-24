"""Ledgers and reports built from rows directly, for the tests of what usage statistics show."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo

from agylib.stats_ledger import Entry, Ledger
from agylib.stats_query import Query
from agylib.stats_rates import Prices
from agylib.stats_records import ModelName
from agylib.stats_scan import BUCKET_MS, AccountRows, Row
from agylib.stats_totals import Report, build_report

UTC = timezone.utc
EAST = timezone(timedelta(hours=8))
INDIA = timezone(timedelta(hours=5, minutes=30))
TODAY = date(2026, 12, 18)
NEON = ModelName("Gemini 4 Neon", "gemini-4-neon")
SONNET = ModelName("Claude Sonnet 5.5", "claude-sonnet-5-5")
NO_PRICES = Prices({})


def bucket_at(day: date, hour: int = 12, minute: int = 0, zone: tzinfo = EAST) -> int:
    moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    return int(moment.timestamp() * 1000) // BUCKET_MS


def row(
    bucket: int,
    model: int = 1532,
    requests: int = 1,
    input: int = 10,
    output: int = 20,
    cache_read: int = 30,
    thinking: int = 5,
    timed: int = 0,
    wait_ms: int = 0,
    streamed: int = 0,
    stream_ms: int = 0,
) -> Row:
    return (
        bucket,
        model,
        requests,
        input,
        output,
        cache_read,
        thinking,
        timed,
        wait_ms,
        streamed,
        stream_ms,
    )


def ledger_of(
    *rows: Row,
    source: str = "cli",
    models: dict[int, ModelName] | None = None,
    account: str = "",
) -> Ledger:
    entry = entry_of(*rows, source=source, account=account)
    return Ledger({"/db/1.db": entry}, {1532: NEON} if models is None else models)


def entry_of(
    *rows: Row,
    source: str = "cli",
    account: str = "",
    stamp: str = "stamp",
    accounts_stamp: str = "attribution",
    damaged: int = 0,
    readable: bool = True,
) -> Entry:
    return Entry(
        source,
        stamp,
        accounts_stamp,
        (AccountRows(account, tuple(rows)),) if rows else (),
        damaged,
        readable=readable,
    )


def report(
    ledger: Ledger,
    query: Query | None = None,
    *,
    zone: tzinfo | None = EAST,
    prices: Prices = NO_PRICES,
) -> Report:
    return build_report(ledger, query or Query(), prices, today=TODAY, zone=zone)


def report_at(
    ledger: Ledger,
    query: Query | None = None,
    *,
    now: datetime,
    zone: tzinfo | None = EAST,
    prices: Prices = NO_PRICES,
) -> Report:
    return build_report(ledger, query or Query(), prices, today=TODAY, zone=zone, now=now)


def days_ago(count: int) -> date:
    return TODAY - timedelta(days=count)
