"""What `/stats` answers in a session, within the few seconds a hook may take.

The hook is given ten seconds (`hooks.HOOK_TIMEOUT_SECONDS`), and a first reading of a long
history can take longer. So the answer is made of what is saved plus what a few seconds of
reading add (the newest conversations first). If that is not everything, a reader goes on in the
background, the answer says it is not complete, and the next `/stats` is.

[INPUT]
- agylib._platform::spawn_detached (POS: 平台分发入口)
- agylib.paths::AGY_CORE_BIN (POS: 文件路径常量)
- agylib.quota_calibration::calibrate (POS: 额度估算的滚动校准)
- agylib.quota_observations::load, observations_path (POS: 额度观察日志)
- agylib.state_file::try_exclusive (POS: 共享状态文件)
- agylib.stats_json::report_json (POS: 用量报告的机器可读形式)
- agylib.stats_ledger::load_ledger (POS: 用量账本)
- agylib.stats_query::Query (POS: 用量报告的选项)
- agylib.stats_rates::load_prices (POS: 模型价目)
- agylib.stats_refresh::StatsSettings, forget_saved, outstanding, refresh (POS: 用量账本的刷新)
- agylib.stats_style::Color, Look (POS: 用量报告的配色)
- agylib.stats_totals::build_report (POS: 用量统计的聚合)
- agylib.stats_view::render_report (POS: 用量报告的排版与文案)
[OUTPUT]
- stats_reply: 一次 /stats 的答复
- start_background_reader: 让一个读取进程在会话之外接着读
- answer: 用这台电脑自己的记录答复 /stats
[POS] 会话内的用量统计。不阻塞会话：读不完的交给后台，答复里如实说还没读完。
"""

from __future__ import annotations

import contextlib
import json
import sys
import time
from collections.abc import Callable
from datetime import date

from agylib import _platform
from agylib.paths import AGY_CORE_BIN
from agylib.quota_calibration import calibrate
from agylib.quota_observations import load as load_observations
from agylib.quota_observations import observations_path
from agylib.state_file import try_exclusive
from agylib.stats_json import report_json
from agylib.stats_ledger import load_ledger
from agylib.stats_query import Query
from agylib.stats_rates import load_prices
from agylib.stats_refresh import StatsSettings, forget_saved, outstanding, refresh
from agylib.stats_style import Color, Look
from agylib.stats_totals import build_report
from agylib.stats_view import render_report

# How long a reply may spend reading before it answers with what it has.
_READ_SECONDS = 3.0
# The width of a session's screen is not known to a hook: assume an ordinary window.
_SESSION_COLUMNS = 100


def stats_reply(
    query: Query,
    settings: StatsSettings,
    *,
    today: date,
    start_reader: Callable[[], None],
    read_seconds: float = _READ_SECONDS,
) -> str:
    """The report `query` asks for, from what is saved and `read_seconds` of reading more.

    `start_reader` is called when something is left unread and no one else is reading it.
    """
    with try_exclusive(settings.lock_file) as held:
        # Reading again starts over from nothing. Where another reader holds the lock one is at work
        # already, and what it has saved is the nearest to that there is.
        if held and query.reread:
            forget_saved(settings)
        # Read under the lock: the reader who held it before has saved what it got through.
        ledger = load_ledger(settings.ledger_file)
        if held:
            behind = refresh(settings, ledger, deadline=time.monotonic() + read_seconds).pending
        else:
            behind = outstanding(settings, ledger).pending
    if held and behind:
        start_reader()
    prices = load_prices(settings.rates_file)
    calibration = calibrate(ledger, load_observations(observations_path(settings.ledger_file)))
    report = build_report(ledger, query, prices, today=today, calibration=calibration)
    if query.as_json:
        # Indented, so no line is long enough for the session's screen to break it in two.
        return json.dumps(report_json(report, prices, behind), ensure_ascii=False, indent=2)
    # Eight colours only: how many a session's screen shows is not known either.
    look = Look(Color.NONE if query.plain else Color.BASIC, query.palette)
    return render_report(report, look, query.columns or _SESSION_COLUMNS, prices, behind)


def start_background_reader() -> None:
    """Have the rest read by a process of its own, which goes on after the session's hook ends."""
    # Failing to start only leaves the next `/stats` to read some more.
    with contextlib.suppress(OSError):
        _platform.spawn_detached([sys.executable, str(AGY_CORE_BIN), "stats", "--refresh"])


def answer(query: Query) -> str:
    """`stats_reply` for the conversations of the person at this machine."""
    return stats_reply(
        query, StatsSettings(), today=date.today(), start_reader=start_background_reader
    )
