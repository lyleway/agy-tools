"""The usage report as text for a terminal or an agy session: totals, heatmap, models, accounts,
days.

Whatever the numbers cannot be trusted for is said under them in plain words: databases still
being read, records that could not be read, requests of models that have no price. A report never
shows a part as the whole.

[INPUT]
- agylib.render::display_width, pad_to (POS: 终端渲染)
- agylib.stats_format::count, money, percent, seconds, short_date, speed, tokens
  (POS: 用量报告的数字格式)
- agylib.stats_heatmap (POS: 用量热力图的绘制)
- agylib.stats_query::Period, Source (POS: 用量报告的选项)
- agylib.stats_rates::SNAPSHOT_DATE, SNAPSHOT_SOURCE, Prices (POS: 模型价目)
- agylib.stats_style::Look (POS: 用量报告的配色)
- agylib.quota_estimate::QuotaEstimate (POS: 额度估算)
- agylib.stats_totals::ACCOUNT_WINDOWS, AccountUsage, ModelUsage, Report (POS: 用量统计的聚合)
- agylib.stats_usage::Usage (POS: 用量的一组数字)
- agylib.supervisor_messages::short (POS: 监管提示文案)
[OUTPUT]
- render_report: 把一份报告排成给人看的文字
[POS] 用量报告的排版与文案。
"""

from __future__ import annotations

from collections import Counter

from agylib import stats_heatmap
from agylib.quota_estimate import QuotaEstimate
from agylib.render import display_width, pad_to
from agylib.stats_format import count, money, percent, seconds, short_date, speed, tokens
from agylib.stats_query import Period, Source
from agylib.stats_rates import SNAPSHOT_DATE, SNAPSHOT_SOURCE, Prices
from agylib.stats_style import Look
from agylib.stats_totals import ACCOUNT_WINDOWS, AccountUsage, ModelUsage, Report
from agylib.stats_usage import Usage
from agylib.supervisor_messages import short

_PERIOD_NAMES = {
    Period.TODAY: "今天",
    Period.WEEK: "近 7 天",
    Period.MONTH: "近 30 天",
    Period.ALL: "全部时间",
}
_SOURCE_NAMES = {"cli": "命令行", "desktop": "桌面应用"}
_INDENT = "  "
_TOP_MODELS = 8
_BAR_WIDTH = 24
_LABEL_WIDTH = 10
_MODEL_COLUMNS = ("模型", "请求", "Tokens", "缓存命中", "首字", "速度", "估算费用")
_ACCOUNT_COLUMNS = ("账号", "近 5 小时", "近 7 天", "近 30 天", "全部")


def _pairs(rows: list[tuple[str, str]], look: Look) -> list[str]:
    return [f"{_INDENT}{look.dim(pad_to(label, _LABEL_WIDTH))}{text}" for label, text in rows]


def _header(report: Report, look: Look, pending: int) -> list[str]:
    query = report.query
    span = _PERIOD_NAMES[query.period]
    if report.since is not None and query.period is not Period.TODAY:
        span += f"（{short_date(report.since)} 至 {short_date(report.today)}）"
    lines = [f"{look.accent('agy管家 · 用量统计', bold=True)} · {span}"]
    filters = []
    if query.model:
        filters.append(f"模型含「{query.model}」")
    if query.source is not Source.ALL:
        filters.append(f"只看{_SOURCE_NAMES[query.source.value]}")
    if filters:
        lines.append(look.dim(f"筛选：{'、'.join(filters)}"))
    if pending:
        lines.append(
            look.warning(f"还有 {pending} 个对话没有读完，下面的数字还不完整；过一会儿再看会更完整")
        )
    return lines


def _nothing_to_show(report: Report) -> str:
    coverage = report.coverage
    if coverage.databases and coverage.unrecognized == coverage.databases:
        return "这个版本的 agy管家 读不懂 agy 保存用量的方式，暂时没法统计，请更新 agy管家"
    if coverage.damaged:
        return f"有 {count(coverage.damaged)} 条记录读不懂，没有统计在内"
    if coverage.databases and (report.query.model or report.query.source is not Source.ALL):
        return "这些筛选条件下没有用量记录"
    return "还没有找到 agy 的用量记录，用 agy 聊几句之后再来看"


def _cards(report: Report, look: Look) -> list[str]:
    overview = report.overview
    month = overview.month
    average = month.tokens // overview.month_active_days if overview.month_active_days else 0
    streak = f" · 连续 {overview.current_streak} 天" if overview.current_streak else ""
    ever = overview.everything
    return _pairs(
        [
            (
                "累计",
                f"{tokens(ever.tokens)} tokens · {count(ever.requests)} 次请求"
                f" · 活跃 {overview.active_days} 天",
            ),
            ("今天", f"{tokens(overview.today.tokens)} · {count(overview.today.requests)} 次请求"),
            (
                "本月",
                f"{tokens(month.tokens)} · 日均 {tokens(average)}"
                f"（活跃 {overview.month_active_days} 天）",
            ),
            (
                "今年",
                f"{tokens(overview.year.tokens)} · 活跃 {overview.year_active_days} 天{streak}",
            ),
        ],
        look,
    )


def _heatmap(report: Report, look: Look, columns: int) -> list[str]:
    overview = report.overview
    weeks = stats_heatmap.weeks_for(columns, report.query.full_year)
    grid = stats_heatmap.render(overview.daily_tokens, report.today, weeks, look)
    facts = []
    if overview.peak is not None:
        facts.append(f"峰值 {short_date(overview.peak[0])} · {tokens(overview.peak[1])}")
    if overview.longest_streak:
        facts.append(f"最长连续 {overview.longest_streak} 天")
    legend = f"{stats_heatmap.legend(look)}   {look.dim(' · '.join(facts))}".rstrip()
    return [look.bold(f"近 {weeks} 周活跃度"), *(_INDENT + line for line in grid), _INDENT + legend]


def _period(report: Report, look: Look) -> list[str]:
    usage, costs = report.usage, report.costs
    title = look.bold(_PERIOD_NAMES[report.query.period])
    if usage.requests == 0:
        return [title, _INDENT + look.dim("这段时间没有用量记录")]
    thinking = f"（其中思考 {tokens(usage.thinking)}）" if usage.thinking else ""
    cached = f"（命中率 {percent(usage.cache_hit)}）" if usage.cache_read else ""
    rows = [
        ("请求", f"{count(usage.requests)} 次"),
        ("输入", tokens(usage.input)),
        ("输出", f"{tokens(usage.output)}{thinking}"),
        ("缓存读取", f"{tokens(usage.cache_read)}{cached}"),
        ("合计", f"{tokens(usage.tokens)} tokens"),
    ]
    if usage.wait_seconds is not None:
        rows.append(("首字等待", seconds(usage.wait_seconds)))
    if usage.speed is not None:
        rows.append(("输出速度", f"{speed(usage.speed)} tokens/秒"))
    if costs.spent > 0:
        saved = f"（缓存省下约 {money(costs.saved)}）" if costs.saved >= 0.005 else ""
        rows.append(("估算费用", f"{money(costs.spent)}{saved}"))
    elif costs.unpriced_requests:
        rows.append(("估算费用", look.dim("这些模型都没有价格，没法估算")))
    return [title, *_pairs(rows, look)]


def _rest(models: tuple[ModelUsage, ...]) -> ModelUsage:
    priced = [model.cost for model in models if model.cost is not None]
    return ModelUsage(
        f"其余 {len(models)} 个模型",
        "",
        sum((model.usage for model in models), Usage()),
        sum(priced) if priced else None,
    )


def _model_line(model: ModelUsage) -> list[str]:
    usage = model.usage
    return [
        model.label,
        count(usage.requests),
        tokens(usage.tokens),
        percent(usage.cache_hit),
        seconds(usage.wait_seconds),
        "—" if usage.speed is None else f"{speed(usage.speed)}/秒",
        "—" if model.cost is None else money(model.cost),
    ]


def _grid(rows: list[list[str]], left: int = 1) -> list[str]:
    """`rows` as lines whose columns line up: the first `left` to the left, the others right."""
    widths = [max(display_width(row[column]) for row in rows) for column in range(len(rows[0]))]
    return [
        _INDENT
        + "  ".join(
            pad_to(cell, widths[column], "left" if column < left else "right")
            for column, cell in enumerate(row)
        ).rstrip()
        for row in rows
    ]


def _account_line(account: AccountUsage, label: str) -> list[str]:
    values = []
    for name in ACCOUNT_WINDOWS:
        usage = account.windows[name]
        values.append("—" if usage.tokens == 0 else tokens(usage.tokens))
    return [label, *values]


def _accounts(report: Report, look: Look) -> list[str]:
    if not report.accounts:
        return []
    brief = {
        account.account: short(account.account) for account in report.accounts if account.account
    }
    used = Counter(brief.values())
    labels = [
        "未归因（旧记录）"
        if account.account == ""
        else account.account
        if used[brief[account.account]] > 1
        else brief[account.account]
        for account in report.accounts
    ]
    header = [look.dim(column) for column in _ACCOUNT_COLUMNS]
    lines = [
        look.bold("按账号"),
        *_grid(
            [
                header,
                *(
                    _account_line(account, label)
                    for account, label in zip(report.accounts, labels, strict=True)
                ),
            ]
        ),
    ]
    if any(account.account == "" for account in report.accounts):
        note = "按账号从本版本开始记录；更早的用量无法归属账号，列在「未归因（旧记录）」"
        lines.append(look.dim(_INDENT + note))
    return lines


def _quota_estimates(quota: QuotaEstimate, look: Look) -> list[str]:
    if not any(model.raw_factor is not None for model in quota.models):
        return []
    rows = []
    for model in quota.models:
        values = []
        for name in ("5h", "week", "month"):
            raw = model.windows[name].raw
            values.append("—" if raw is None else tokens(round(raw)))
        rows.append([model.label, f"{model.weight:.2f}", *values])
    header = [look.dim(column) for column in ("模型", "权重", "5 小时", "每周", "每月")]
    source = "滚动校准" if quota.source == "rolling" else "内置校准"
    meta = (
        f"每账号 · {quota.plan} · {source} · {quota.samples} 组样本（{quota.calibrated_at}）；"
        "非官方估算"
    )
    lines = [
        look.bold("额度估算（实验性）"),
        *_grid([header, *rows]),
        look.dim(_INDENT + meta),
        look.dim(_INDENT + "月为周×30/7外推；按该模型已归因用量中的缓存与输出占比折算 raw tokens"),
    ]
    if quota.uncalibrated:
        lines.append(look.dim(_INDENT + "其他模型尚未校准，未列出"))
    return lines


def _models(report: Report, look: Look) -> list[str]:
    if not report.models:
        return []
    listed = list(report.models[:_TOP_MODELS])
    if len(report.models) > _TOP_MODELS:
        listed.append(_rest(report.models[_TOP_MODELS:]))
    header = [look.dim(column) for column in _MODEL_COLUMNS]
    lines = [look.bold("按模型"), *_grid([header, *(_model_line(model) for model in listed)])]
    if len(report.by_source) > 1:
        parts = [
            f"{_SOURCE_NAMES.get(name, name)} {tokens(usage.tokens)}"
            for name, usage in sorted(report.by_source.items())
        ]
        lines.append(_INDENT + look.dim(f"来源：{' · '.join(parts)}"))
    return lines


def _recent(report: Report, look: Look) -> list[str]:
    busiest = max(day.usage.tokens for day in report.recent)
    rows = []
    for item in report.recent:
        label, usage = look.dim(short_date(item.day)), item.usage
        if usage.tokens == 0:
            rows.append([label, look.dim("·"), "", "", ""])
            continue
        bar = "█" * max(1, round(_BAR_WIDTH * usage.tokens / busiest))
        cost = money(item.cost) if item.cost > 0 else ""
        rows.append(
            [label, look.accent(bar), tokens(usage.tokens), f"{count(usage.requests)} 次", cost]
        )
    return [look.bold(f"最近 {len(report.recent)} 天"), *_grid(rows, left=2)]


def _notes(report: Report, prices: Prices, look: Look) -> list[str]:
    coverage, costs = report.coverage, report.costs
    notes = []
    if coverage.unrecognized:
        notes.append(f"有 {coverage.unrecognized} 个对话的记录格式认不出来，没有统计在内")
    if coverage.damaged:
        notes.append(f"有 {count(coverage.damaged)} 条记录读不懂，没有统计在内")
    if costs.unpriced_requests:
        notes.append(f"有 {count(costs.unpriced_requests)} 次请求的模型没有价格，没有计入费用")
        if unpriced := [model.key for model in report.models if model.cost is None and model.key]:
            notes.append(_INDENT + "、".join(unpriced))
    if prices.ignored:
        names = "、".join(name or "（没有名字）" for name in prices.ignored)
        notes.append(f"有 {len(prices.ignored)} 项自定价格没有生效（写法不对或数字不合理）：")
        notes.append(f"{_INDENT}{names}")
    if costs.spent > 0:
        # Two short lines: a note longer than an 80-column window would wrap under its margin.
        notes.append(
            f"费用按 {SNAPSHOT_SOURCE} 在 {SNAPSHOT_DATE} 的公开价目折算，是估算值，不是账单"
        )
        notes.append("agy 用的是订阅额度，不会按这个数收费")
    notes.append("只读取 agy 在本机保存的用量数字与账号归属，不读对话内容，也不联网")
    return [look.dim(_INDENT + note) for note in notes]


def render_report(
    report: Report, look: Look, columns: int, prices: Prices, pending: int = 0
) -> str:
    """`report` as text for a screen `columns` wide.

    `pending` is how many of agy's databases are not read up to date yet; the numbers say so.
    """
    header = _header(report, look, pending)
    if report.overview.everything.requests == 0:
        return "\n".join([*header, "", _INDENT + look.dim(_nothing_to_show(report))])
    sections = [
        header,
        _cards(report, look),
        _heatmap(report, look, columns),
        _period(report, look),
        _models(report, look),
        _accounts(report, look),
        _quota_estimates(report.quota_estimates, look),
        _recent(report, look),
        _notes(report, prices, look),
    ]
    return "\n\n".join("\n".join(section) for section in sections if section)
