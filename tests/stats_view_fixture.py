"""What the tests of the usage report's text share: its look, two models and a busy ledger."""

from __future__ import annotations

from agylib.stats_ledger import Ledger
from agylib.stats_query import Query
from agylib.stats_rates import Prices, Rate
from agylib.stats_records import ModelName
from agylib.stats_scan import Row
from agylib.stats_style import Color, Look
from agylib.stats_view import render_report
from tests.stats_report_fixture import (
    NO_PRICES,
    TODAY,
    bucket_at,
    days_ago,
    ledger_of,
    report,
    row,
)

PLAIN = Look(Color.NONE)
# Models of their own, so that no built-in price decides what these tests see: one has a price
# (a dollar for a million tokens sent, two for those that came back, half for those cached).
ALPHA = ModelName("Alpha Test", "alpha-test")
BETA = ModelName("Beta Test", "beta-test")
ALPHA_PRICE = Prices({"alpha-test": Rate(1.0, 2.0, 0.5)})


def view(
    ledger: Ledger,
    query: Query | None = None,
    *,
    prices: Prices = NO_PRICES,
    pending: int = 0,
    columns: int = 120,
    look: Look = PLAIN,
) -> str:
    return render_report(report(ledger, query, prices=prices), look, columns, prices, pending)


def block(text: str, title: str) -> list[str]:
    """The lines of the part of a report that starts with the heading `title`."""
    for part in text.split("\n\n"):
        lines = part.split("\n")
        if lines[0].startswith(title):
            return lines
    raise AssertionError(f"no part named {title!r} in:\n{text}")


def alpha_ledger(*rows: Row) -> Ledger:
    """Requests of `ALPHA` alone (model number 1532, which `row` defaults to)."""
    return ledger_of(*rows, models={1532: ALPHA})


def busy_ledger() -> Ledger:
    """Today, five days ago and 40 days ago, of two models."""
    return ledger_of(
        row(bucket_at(TODAY), requests=10, input=1_000_000, output=200_000, cache_read=9_000_000),
        row(bucket_at(days_ago(5)), model=1405, requests=4, input=300, output=100, cache_read=0),
        row(bucket_at(days_ago(40)), requests=2, input=5, output=5, cache_read=0),
        models={1532: ALPHA, 1405: BETA},
    )
