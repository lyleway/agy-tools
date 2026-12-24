"""The whole-history overview of a usage report: all time, today, month, year, streaks and days.

[INPUT]
- agylib.stats_usage::Usage (POS: 用量的一组数字)
[OUTPUT]
- Overview: 全部时间、今天、本月、今年、活跃天数、连续使用、峰值与每日 token
- build_overview: 从按天的用量算出总览
[POS] 用量总览。只按天相加，不读文件，也不依赖当前时间范围。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from agylib.stats_usage import Usage


@dataclass(frozen=True, slots=True)
class Overview:
    """Everything the filters let through, whatever the period asked for."""

    everything: Usage
    active_days: int
    today: Usage
    month: Usage
    month_active_days: int
    year: Usage
    year_active_days: int
    current_streak: int
    longest_streak: int
    peak: tuple[date, int] | None
    daily_tokens: Mapping[date, int]


def build_overview(daily: Mapping[date, Usage], today: date) -> Overview:
    active = sorted(day for day, usage in daily.items() if usage.tokens > 0)
    longest = run = 0
    previous: date | None = None
    for day in active:
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    # A streak still counts when nothing was done yet today.
    cursor = today if today in daily and daily[today].tokens > 0 else today - timedelta(days=1)
    current = 0
    while cursor in daily and daily[cursor].tokens > 0:
        current += 1
        cursor -= timedelta(days=1)

    def total(days: list[date]) -> Usage:
        return sum((daily[day] for day in days), Usage())

    in_month = [day for day in active if (day.year, day.month) == (today.year, today.month)]
    in_year = [day for day in active if day.year == today.year]
    peak = max(active, key=lambda day: daily[day].tokens, default=None)
    return Overview(
        everything=total(active),
        active_days=len(active),
        today=daily.get(today, Usage()),
        month=total(in_month),
        month_active_days=len(in_month),
        year=total(in_year),
        year_active_days=len(in_year),
        current_streak=current,
        longest_streak=longest,
        peak=(peak, daily[peak].tokens) if peak is not None else None,
        daily_tokens={day: daily[day].tokens for day in active},
    )
