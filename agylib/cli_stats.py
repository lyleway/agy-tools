"""agy-core's `stats` command: how much agy has been used, read from agy's own records.

[INPUT]
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
- agylib.state_file::try_exclusive, wait_exclusive (POS: 共享状态文件)
- agylib.stats_json::report_json (POS: 用量报告的机器可读形式)
- agylib.stats_ledger::Ledger, load_ledger (POS: 用量账本)
- agylib.stats_query::Palette, Period, Query, Source (POS: 用量报告的选项)
- agylib.stats_rates::load_prices (POS: 模型价目)
- agylib.stats_refresh::outstanding, refresh (POS: 用量账本的刷新)
- agylib.stats_style::Look, detect_color (POS: 用量报告的配色)
- agylib.stats_totals::build_report (POS: 用量统计的聚合)
- agylib.stats_view::render_report (POS: 用量报告的排版与文案)
[OUTPUT]
- add_stats_command: 把 stats 命令登记到命令行解析器
- run_stats: `stats [today|7d|30d|all] [--source S] [--model TEXT] [--palette P] [--52w] [--json]`
  与只更新、不显示的 `stats --refresh`
[POS] agy-core 的用量统计命令。先把变过的对话读到最新，再给人看文字，`--json` 给脚本和别的工具。
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import date

from agylib.cli_env import Environment, emit
from agylib.state_file import try_exclusive, wait_exclusive
from agylib.stats_json import report_json
from agylib.stats_ledger import Ledger, load_ledger
from agylib.stats_query import Palette, Period, Query, Source
from agylib.stats_rates import load_prices
from agylib.stats_refresh import StatsSettings, outstanding, refresh
from agylib.stats_style import Look, detect_color
from agylib.stats_totals import build_report
from agylib.stats_view import render_report

# A first reading of a long history can take a while; another reader at work is waited for.
_LOCK_WAIT_SECONDS = 120.0
# Piped to a file or another program there is no screen to measure: draw the whole year.
_UNKNOWN_COLUMNS = 120


class _Announcer:
    """Tells a terminal how far the reading has got on one line, and takes the line back."""

    def __init__(self) -> None:
        self._shown = False

    def __call__(self, done: int, total: int) -> None:
        print(f"\r正在读取 agy 的对话记录 {done + 1}/{total}", end="", file=sys.stderr, flush=True)
        self._shown = True

    def clear(self) -> None:
        if self._shown:
            print("\r\033[K", end="", file=sys.stderr, flush=True)


def _brought_up_to_date(settings: StatsSettings) -> tuple[Ledger, int]:
    """The ledger read up to date, and how many databases are still behind (none if all)."""
    announcer = _Announcer()
    with wait_exclusive(settings.lock_file, _LOCK_WAIT_SECONDS) as held:
        # Read under the lock: the reader who held it before has saved what it got through.
        ledger = load_ledger(settings.ledger_file)
        if held:
            try:
                progress = refresh(
                    settings, ledger, on_progress=announcer if sys.stderr.isatty() else None
                )
            finally:
                announcer.clear()
            return ledger, progress.pending
    # Another reader has not finished in all that time: show what it has saved so far.
    return ledger, outstanding(settings, ledger).pending


def _refresh_only(settings: StatsSettings) -> int:
    with try_exclusive(settings.lock_file) as held:
        if held:
            refresh(settings, load_ledger(settings.ledger_file))
    return 0


def run_stats(args: argparse.Namespace, env: Environment) -> int:
    if args.refresh:
        return _refresh_only(env.stats)
    query = Query(
        period=Period(args.period),
        source=Source(args.source),
        model=args.model,
        palette=Palette(args.palette),
        full_year=args.full_year,
    )
    ledger, pending = _brought_up_to_date(env.stats)
    prices = load_prices(env.stats.rates_file)
    report = build_report(ledger, query, prices, today=date.today())
    if args.json:
        emit(report_json(report, prices, pending))
        return 0
    look = Look(detect_color(os.environ, sys.stdout.isatty()), query.palette)
    columns = shutil.get_terminal_size(fallback=(_UNKNOWN_COLUMNS, 24)).columns
    print(render_report(report, look, columns, prices, pending), flush=True)
    return 0


def add_stats_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    stats = commands.add_parser(
        "stats", help="how much agy has been used: tokens, models, a heatmap, an estimated cost"
    )
    stats.add_argument(
        "period",
        nargs="?",
        choices=[period.value for period in Period],
        default=Period.WEEK.value,
        help="the period (default 7d)",
    )
    stats.add_argument(
        "--source",
        choices=[source.value for source in Source],
        default=Source.ALL.value,
        help="only the terminal agy's use or only the Antigravity app's",
    )
    stats.add_argument("--model", default="", help="only models whose name or id contains this")
    stats.add_argument(
        "--palette",
        choices=[palette.value for palette in Palette],
        default=Palette.PURPLE.value,
        help="the colours of the heatmap",
    )
    stats.add_argument(
        "--52w",
        dest="full_year",
        action="store_true",
        help="draw the heatmap a full year wide whatever the width of the screen",
    )
    stats.add_argument(
        "--json", action="store_true", help="print JSON, for scripts and other tools"
    )
    stats.add_argument(
        "--refresh",
        action="store_true",
        help="only read what changed into the saved totals, and print nothing",
    )
    stats.set_defaults(run=run_stats)
