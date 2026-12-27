"""Turn the ledger's sums into what a usage report shows: totals, models, accounts, days and costs.

Days are the reader's own calendar days. The ledger's quarter-hour sums are exact for every time
zone, so each is placed on its local day once and no request is ever split between two days. A
model is whatever id agy names it by: the same model under several display names (agy has
renamed some) is one row, and a model agy gives no name or whose price is not known stays in the
report, as itself and as unpriced, never merged into another and never priced at zero.

[INPUT]
- agylib.stats_ledger::Ledger (POS: 用量账本)
- agylib.stats_query::Query, Period, Source (POS: 用量报告的选项)
- agylib.stats_rates::Prices, Rate (POS: 模型价目)
- agylib.stats_records::ModelName, unknown_model (POS: 用量记录的含义)
- agylib.stats_scan::BUCKET_MS (POS: 对话库的读取)
[OUTPUT]
- Costs / ModelUsage / AccountUsage / DayUsage / Coverage / Report: 报告里的各部分数据
- build_report: 按选项、价目与「今天」从账本算出一份报告
- RECENT_DAYS: 「最近几天」一栏的天数
[POS] 用量统计的聚合。只做算术与分组，不读文件、不排版。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo

from agylib.quota_estimate import Calibration, QuotaEstimate, estimate
from agylib.stats_ledger import Ledger
from agylib.stats_overview import Overview, build_overview
from agylib.stats_query import Period, Query, Source
from agylib.stats_rates import Prices, Rate
from agylib.stats_records import ModelName, unknown_model
from agylib.stats_scan import BUCKET_MS, Row
from agylib.stats_usage import Usage

RECENT_DAYS = 14
_PER_MILLION = 1_000_000
_PERIOD_DAYS = {Period.TODAY: 1, Period.WEEK: 7, Period.MONTH: 30}
ACCOUNT_WINDOWS = ("5h", "7d", "30d", "all")
_FIVE_HOURS_BUCKETS = 20


@dataclass(frozen=True, slots=True)
class Costs:
    """The estimate for the requests whose model has a price, in US dollars."""

    spent: float = 0.0
    # What the cache saved: the cached tokens at the price of fresh ones, less what they cost.
    saved: float = 0.0
    # Requests of models without a price, which are left out of both.
    unpriced_requests: int = 0


@dataclass(frozen=True, slots=True)
class ModelUsage:
    label: str
    # The id the model's price is filed under (without effort level); empty when agy never named it.
    key: str
    usage: Usage
    # None when the model has no price.
    cost: float | None


@dataclass(frozen=True, slots=True)
class AccountUsage:
    """One account's usage in the rolling windows the panel shows at once."""

    # Empty when the record could not be attributed to an account.
    account: str
    windows: Mapping[str, Usage]
    # Estimated cost of each window; unpriced models add nothing.
    costs: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class DayUsage:
    day: date
    usage: Usage
    # The estimate for the day's requests whose model has a price.
    cost: float


@dataclass(frozen=True, slots=True)
class Coverage:
    """How much of what agy keeps could be counted."""

    databases: int
    # Databases in a layout this code does not know.
    unrecognized: int
    # Records that looked like requests but could not be read.
    damaged: int


@dataclass(frozen=True, slots=True)
class Report:
    query: Query
    today: date
    # The first day of the period; None for all time.
    since: date | None
    usage: Usage
    costs: Costs
    models: tuple[ModelUsage, ...]
    # Attributed accounts by all-time tokens, the unattributed record last.
    accounts: tuple[AccountUsage, ...]
    # Experimental per-account token-quota estimates; not an official quota.
    quota_estimates: QuotaEstimate
    recent: tuple[DayUsage, ...]
    by_source: Mapping[str, Usage]
    overview: Overview
    coverage: Coverage


@dataclass(slots=True)
class _Sum:
    """A running total; adding rows to it makes no object per row, which a long ledger needs."""

    requests: int = 0
    input: int = 0
    output: int = 0
    cache_read: int = 0
    thinking: int = 0
    timed: int = 0
    wait_ms: int = 0
    streamed: int = 0
    stream_ms: int = 0

    def add(self, row: Row) -> None:
        self.requests += row[2]
        self.input += row[3]
        self.output += row[4]
        self.cache_read += row[5]
        self.thinking += row[6]
        self.timed += row[7]
        self.wait_ms += row[8]
        self.streamed += row[9]
        self.stream_ms += row[10]

    def usage(self) -> Usage:
        return Usage(
            self.requests,
            self.input,
            self.output,
            self.cache_read,
            self.thinking,
            self.timed,
            self.wait_ms,
            self.streamed,
            self.stream_ms,
        )


@dataclass(slots=True)
class _Model:
    labels: set[str]
    price_key: str
    total: _Sum


def _spent(rate: Rate, input_: int, output: int, cache_read: int) -> float:
    """What these tokens cost at `rate`, in US dollars."""
    return (
        input_ * rate.input + output * rate.output + cache_read * rate.cache_read
    ) / _PER_MILLION


def _cost(usage: Usage, price_key: str, prices: Prices) -> tuple[float, float] | None:
    """What `usage` cost and what its cache saved; None when the model has no price."""
    rate = prices.rate_of(price_key)
    if rate is None:
        return None
    saved = usage.cache_read * (rate.input - rate.cache_read)
    return _spent(rate, usage.input, usage.output, usage.cache_read), saved / _PER_MILLION


@dataclass(slots=True)
class _AccountTotal:
    windows: dict[str, _Sum] = field(
        default_factory=lambda: {name: _Sum() for name in ACCOUNT_WINDOWS}
    )
    costs: dict[str, float] = field(default_factory=lambda: dict.fromkeys(ACCOUNT_WINDOWS, 0.0))

    def add(
        self,
        item: Row,
        day: date,
        cost: float,
        five_h_cutoff: int,
        week_since: date,
        month_since: date,
    ) -> None:
        windows, costs = self.windows, self.costs
        windows["all"].add(item)
        costs["all"] += cost
        if day >= month_since:
            windows["30d"].add(item)
            costs["30d"] += cost
            if day >= week_since:
                windows["7d"].add(item)
                costs["7d"] += cost
        if item[0] >= five_h_cutoff:
            windows["5h"].add(item)
            costs["5h"] += cost


@dataclass(slots=True)
class _Tally:
    """What the rows add up to, by day, by model, by source and by account."""

    daily: defaultdict[date, _Sum] = field(default_factory=lambda: defaultdict(_Sum))
    models: dict[str, _Model] = field(default_factory=dict)
    by_source: defaultdict[str, _Sum] = field(default_factory=lambda: defaultdict(_Sum))
    accounts: dict[str, _AccountTotal] = field(default_factory=dict)
    # What each of the recent days cost, as far as the models have a price.
    recent_cost: defaultdict[date, float] = field(default_factory=lambda: defaultdict(float))


def _tally(
    ledger: Ledger,
    query: Query,
    prices: Prices,
    *,
    since: date | None,
    recent_since: date,
    zone: tzinfo | None,
    week_since: date,
    month_since: date,
    five_h_cutoff: int,
) -> _Tally:
    """Add up every row the filters let through; `since` limits the models and sources only."""
    needle = query.model.lower()
    days: dict[int, date] = {}
    known: dict[int, tuple[ModelName, Rate | None] | None] = {}

    def model_of(number: int) -> tuple[ModelName, Rate | None] | None:
        """The model's name and price; None when the model filter leaves it out."""
        if number not in known:
            name = ledger.models.get(number) or unknown_model(number)
            wanted = not needle or needle in name.label.lower() or needle in name.key
            known[number] = (name, prices.rate_of(name.key)) if wanted else None
        return known[number]

    tally = _Tally()
    for entry in ledger.entries.values():
        if query.source is not Source.ALL and entry.source != query.source.value:
            continue
        for block in entry.accounts:
            account = tally.accounts.get(block.account)
            if account is None:
                account = tally.accounts[block.account] = _AccountTotal()
            for item in block.rows:
                found = model_of(item[1])
                if found is None:
                    continue
                name, rate = found
                day = days.get(item[0])
                if day is None:
                    day = days[item[0]] = datetime.fromtimestamp(
                        item[0] * BUCKET_MS // 1000, zone
                    ).date()
                tally.daily[day].add(item)
                row_cost = _spent(rate, item[3], item[4], item[5]) if rate is not None else 0.0
                if rate is not None and day >= recent_since:
                    tally.recent_cost[day] += row_cost
                if since is None or day >= since:
                    key = name.key or name.label
                    group = tally.models.get(key)
                    if group is None:
                        group = tally.models[key] = _Model(set(), name.key, _Sum())
                    group.labels.add(name.label)
                    group.total.add(item)
                    tally.by_source[entry.source].add(item)
                account.add(item, day, row_cost, five_h_cutoff, week_since, month_since)
    return tally


def build_report(
    ledger: Ledger,
    query: Query,
    prices: Prices,
    *,
    today: date,
    zone: tzinfo | None = None,
    now: datetime | None = None,
    calibration: Calibration | None = None,
) -> Report:
    """The report `query` asks for as of `today` in `zone` (the machine's own when None).

    `now` anchors the rolling 5-hour account window; None reads the clock. `calibration` overrides
    the built-in quota-estimate parameters when a rolling calibration was fitted.
    """
    days_back = _PERIOD_DAYS.get(query.period)
    since = today - timedelta(days=days_back - 1) if days_back else None
    recent_days = [today - timedelta(days=offset) for offset in range(RECENT_DAYS - 1, -1, -1)]
    week_since = today - timedelta(days=_PERIOD_DAYS[Period.WEEK] - 1)
    month_since = today - timedelta(days=_PERIOD_DAYS[Period.MONTH] - 1)
    moment = now if now is not None else datetime.now(zone)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone)
    five_h_cutoff = int(moment.timestamp() * 1000) // BUCKET_MS - (_FIVE_HOURS_BUCKETS - 1)
    tally = _tally(
        ledger,
        query,
        prices,
        since=since,
        recent_since=recent_days[0],
        zone=zone,
        week_since=week_since,
        month_since=month_since,
        five_h_cutoff=five_h_cutoff,
    )

    rows: list[ModelUsage] = []
    spent = saved = 0.0
    unpriced = 0
    for group in tally.models.values():
        label = max(group.labels, key=lambda text: (len(text), text))
        usage = group.total.usage()
        priced = _cost(usage, group.price_key, prices)
        if priced is None:
            unpriced += usage.requests
        else:
            spent += priced[0]
            saved += priced[1]
        rows.append(ModelUsage(label, group.price_key, usage, priced[0] if priced else None))
    rows.sort(key=lambda row: (-row.usage.tokens, row.label))
    accounts = [
        AccountUsage(
            account,
            {name: total.windows[name].usage() for name in ACCOUNT_WINDOWS},
            {name: total.costs[name] for name in ACCOUNT_WINDOWS},
        )
        for account, total in tally.accounts.items()
    ]
    accounts.sort(key=lambda row: (row.account == "", -row.windows["all"].tokens, row.account))

    per_day = {day: total.usage() for day, total in tally.daily.items()}
    return Report(
        query=query,
        today=today,
        since=since,
        usage=sum((row.usage for row in rows), Usage()),
        costs=Costs(spent, saved, unpriced),
        models=tuple(rows),
        accounts=tuple(accounts),
        quota_estimates=estimate(ledger, calibration),
        recent=tuple(
            DayUsage(day, per_day.get(day, Usage()), tally.recent_cost.get(day, 0.0))
            for day in recent_days
        ),
        by_source={source: total.usage() for source, total in tally.by_source.items()},
        overview=build_overview(per_day, today),
        coverage=Coverage(
            len(ledger.entries),
            sum(not entry.readable for entry in ledger.entries.values()),
            sum(entry.damaged for entry in ledger.entries.values()),
        ),
    )
