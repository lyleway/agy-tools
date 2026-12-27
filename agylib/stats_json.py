"""The usage report as JSON for scripts and other tools, with the per-account windows.

[INPUT]
- agylib.stats_ledger::Ledger (POS: 用量账本)
- agylib.stats_query::Period, Query (POS: 用量报告的选项)
- agylib.stats_rates::SNAPSHOT_DATE, SNAPSHOT_SOURCE, Prices (POS: 模型价目)
- agylib.stats_totals::ACCOUNT_WINDOWS, AccountUsage, Report, build_report (POS: 用量统计的聚合)
- agylib.stats_usage::Usage (POS: 用量的一组数字)
[OUTPUT]
- report_json: 一份报告的 JSON 对象
- periods_json: 每个时间范围各一份报告，以范围名为键
[POS] 用量报告的机器可读形式。数字与文字报告同源，且同样如实带上「没读完」「没价格」。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, tzinfo

from agylib.quota_estimate import Calibration, quota_json
from agylib.stats_ledger import Ledger
from agylib.stats_query import Period, Query
from agylib.stats_rates import SNAPSHOT_DATE, SNAPSHOT_SOURCE, Prices
from agylib.stats_totals import ACCOUNT_WINDOWS, AccountUsage, Report, build_report
from agylib.stats_usage import Usage


def _usage(usage: Usage) -> dict[str, object]:
    return {
        "requests": usage.requests,
        "input": usage.input,
        "output": usage.output,
        "cache_read": usage.cache_read,
        "thinking": usage.thinking,
        "tokens": usage.tokens,
        "cache_hit": usage.cache_hit,
        # The averages over the requests that were timed; None when none was.
        "first_text_wait_seconds": usage.wait_seconds,
        "tokens_per_second": usage.speed,
    }


def _account(account: AccountUsage) -> dict[str, object]:
    return {
        "account": account.account,
        "windows": {
            name: {**_usage(account.windows[name]), "cost": account.costs[name]}
            for name in ACCOUNT_WINDOWS
        },
    }


def report_json(report: Report, prices: Prices, pending: int) -> dict[str, object]:
    """`report` as plain JSON values; `pending` counts the databases not read up to date."""
    query, overview, coverage = report.query, report.overview, report.coverage
    return {
        "period": query.period.value,
        "today": report.today.isoformat(),
        "since": report.since.isoformat() if report.since else None,
        "filters": {"source": query.source.value, "model": query.model},
        "usage": _usage(report.usage),
        "cost": {
            "estimated": report.costs.spent,
            "cache_saved": report.costs.saved,
            "unpriced_requests": report.costs.unpriced_requests,
            "currency": "USD",
            "prices_source": SNAPSHOT_SOURCE,
            "prices_date": SNAPSHOT_DATE,
            "custom_prices_ignored": list(prices.ignored),
        },
        "models": [
            {"id": model.key, "label": model.label, **_usage(model.usage), "cost": model.cost}
            for model in report.models
        ],
        "accounts": [_account(account) for account in report.accounts],
        "quota_estimates": quota_json(report.quota_estimates),
        "sources": {name: _usage(usage) for name, usage in sorted(report.by_source.items())},
        "recent_days": [
            {"date": item.day.isoformat(), **_usage(item.usage), "cost": item.cost}
            for item in report.recent
        ],
        "overview": {
            "everything": _usage(overview.everything),
            "today": _usage(overview.today),
            "month": _usage(overview.month),
            "year": _usage(overview.year),
            "active_days": overview.active_days,
            "month_active_days": overview.month_active_days,
            "year_active_days": overview.year_active_days,
            "current_streak": overview.current_streak,
            "longest_streak": overview.longest_streak,
            "peak": (
                {"date": overview.peak[0].isoformat(), "tokens": overview.peak[1]}
                if overview.peak
                else None
            ),
            "daily_tokens": {
                day.isoformat(): tokens for day, tokens in sorted(overview.daily_tokens.items())
            },
        },
        "coverage": {
            "databases": coverage.databases,
            "unrecognized": coverage.unrecognized,
            "damaged": coverage.damaged,
            "pending": pending,
        },
    }


def periods_json(
    ledger: Ledger,
    query: Query,
    prices: Prices,
    pending: int,
    today: date,
    *,
    zone: tzinfo | None = None,
    now: datetime | None = None,
    calibration: Calibration | None = None,
) -> dict[str, dict[str, object]]:
    """The report of every period, keyed by the period's name, all from one ledger and one day.

    `query` gives the filters; its own period is ignored. Because the periods are cut from the
    same reading of the ledger and the same `now` they cannot disagree with each other.
    """
    moment = now if now is not None else datetime.now(zone)
    return {
        period.value: report_json(
            build_report(
                ledger,
                replace(query, period=period),
                prices,
                today=today,
                zone=zone,
                now=moment,
                calibration=calibration,
            ),
            prices,
            pending,
        )
        for period in Period
    }
