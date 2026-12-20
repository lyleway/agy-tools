"""The activity heatmap: a cell for every day, a column for every week, the busiest days brightest.

A day's brightness follows the logarithm of its tokens, so one huge day does not leave all the
others looking empty. Weeks run Monday to Sunday and the last column is the present week, whose
days to come are left blank.

[INPUT]
- agylib.render::display_width (POS: 终端渲染)
- agylib.stats_style::Color, Look (POS: 用量报告的配色)
[OUTPUT]
- weeks_for: 屏幕有多宽就画几周
- level_of: 一天按用量分到哪一档（0 为没用过，4 为最忙）
- render: 热力图的月份行与七个星期行
- legend: 「少 … 多」图例
[POS] 用量热力图的绘制。
"""

from __future__ import annotations

import math
import sys
from collections.abc import Mapping
from datetime import date, timedelta

from agylib.render import display_width
from agylib.stats_style import Color, Look

# Monday first: the label of each row ("" leaves it unlabelled), then its width in cells.
_ROW_LABELS = ("一", "", "三", "", "五", "", "日")
_LABEL_WIDTH = 3
_CELL_WIDTH = 2
_SHADES = ("·", "░", "▒", "▓", "█")
_SQUARE = "■"
# A day is this bright from this share of the busiest day's logarithm up.
_THRESHOLDS = ((0.82, 4), (0.58, 3), (0.32, 2))
_YEAR_WEEKS, _HALF_YEAR_WEEKS, _SHORT_WEEKS = 52, 32, 20
_YEAR_COLUMNS, _HALF_YEAR_COLUMNS = 116, 74


def weeks_for(columns: int, full_year: bool) -> int:
    """How many weeks fit a screen `columns` wide; a whole year when asked for."""
    if full_year or columns >= _YEAR_COLUMNS:
        return _YEAR_WEEKS
    return _HALF_YEAR_WEEKS if columns >= _HALF_YEAR_COLUMNS else _SHORT_WEEKS


def level_of(tokens: int, peak: int) -> int:
    """0 for a day with no use, else 1 to 4 by how it compares with the busiest day `peak`."""
    if tokens <= 0 or peak <= 0:
        return 0
    ratio = math.log1p(tokens) / math.log1p(peak)
    return next((level for floor, level in _THRESHOLDS if ratio >= floor), 1)


def _glyph(level: int, look: Look) -> str:
    return _SQUARE if look.color is Color.RICH and level else _SHADES[level]


def _month_starts(first_monday: date, weeks: int) -> list[tuple[int, str]]:
    """Where each month's name goes: above the first week whose Monday is in that month."""
    starts: list[tuple[int, str]] = []
    previous = 0
    for column in range(weeks):
        month = (first_monday + timedelta(weeks=column)).month
        if month != previous:
            starts.append((_LABEL_WIDTH + _CELL_WIDTH * column, f"{month}月"))
        previous = month
    return starts


def _axis(first_monday: date, weeks: int) -> str:
    # Later months win a clash, so the name of a month the grid only just touches is dropped.
    kept: list[tuple[int, str]] = []
    limit = sys.maxsize
    for at, name in reversed(_month_starts(first_monday, weeks)):
        if at + display_width(name) + 1 <= limit:
            kept.append((at, name))
            limit = at
    line = ""
    for at, name in reversed(kept):
        line += " " * (at - display_width(line)) + name
    return line


def render(daily: Mapping[date, int], today: date, weeks: int, look: Look) -> list[str]:
    """The month names and one line for each weekday, `weeks` weeks ending with this one."""
    first_monday = today - timedelta(days=today.weekday(), weeks=weeks - 1)
    shown = [first_monday + timedelta(days=offset) for offset in range(weeks * 7)]
    peak = max((daily.get(day, 0) for day in shown if day <= today), default=0)
    lines = [_axis(first_monday, weeks)]
    for row, label in enumerate(_ROW_LABELS):
        cells = []
        for column in range(weeks):
            day = first_monday + timedelta(weeks=column, days=row)
            if day > today:
                cells.append(" " * _CELL_WIDTH)
            else:
                level = level_of(daily.get(day, 0), peak)
                cells.append(f"{look.level(_glyph(level, look), level)} ")
        prefix = f"{label} " if label else " " * _LABEL_WIDTH
        lines.append(prefix + "".join(cells).rstrip())
    return lines


def legend(look: Look) -> str:
    cells = " ".join(look.level(_glyph(level, look), level) for level in range(len(_SHADES)))
    return f"少 {cells} 多"
