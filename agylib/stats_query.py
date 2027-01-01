"""Which usage report is asked for: the period, what to include, how to draw it and read it.

The same words are typed in a session (`/stats 7d --model neon`) and given to the terminal
command, so what each of them can be is named here once.

[INPUT]
- (无)
[OUTPUT]
- Period / Source / Palette: 统计的时间范围、来源与热力图配色
- MIN_COLUMNS / MAX_COLUMNS: 报告版面宽度的取值范围
- Query: 一份用量报告的全部选项
- parse_options: 把一串词（如 `7d --model neon`）读成选项；读不懂则为 None
- parse_columns: 把 `--width` 的宽度文字读成合法列数，不合法时抛 ValueError
[POS] 用量报告的选项。会话里的 /stats 与终端的 agy-core stats 共用同一套词。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum


class Period(str, Enum):
    TODAY = "today"
    WEEK = "7d"
    MONTH = "30d"
    ALL = "all"


class Source(str, Enum):
    ALL = "all"
    CLI = "cli"
    DESKTOP = "desktop"


class Palette(str, Enum):
    PURPLE = "purple"
    GREEN = "green"
    CYAN = "cyan"
    AMBER = "amber"


# The widths a report may be laid out for.
MIN_COLUMNS, MAX_COLUMNS = 60, 240


@dataclass(frozen=True, slots=True)
class Query:
    period: Period = Period.WEEK
    source: Source = Source.ALL
    # Only the models whose name or id contains this (in any letter case); empty means all.
    model: str = ""
    palette: Palette = Palette.PURPLE
    # Draw the heatmap a full year wide whatever the width of the screen.
    full_year: bool = False
    # Lay the report out for a screen this many columns wide; 0 leaves it to the screen itself.
    columns: int = 0
    # No colour at all, even where the screen could show it.
    plain: bool = False
    # The numbers as JSON instead of the text report.
    as_json: bool = False
    # Read every conversation again instead of trusting the totals saved from earlier looks.
    reread: bool = False


# The words that switch an option on, and what each of them does to a query.
_SWITCHES: Mapping[str, Callable[[Query], Query]] = {
    "--52w": lambda query: replace(query, full_year=True),
    "--plain": lambda query: replace(query, plain=True),
    "--json": lambda query: replace(query, as_json=True),
    "--no-cache": lambda query: replace(query, reread=True),
}
_VALUES = ("--model", "--source", "--palette", "--width")


def parse_columns(text: str) -> int:
    """A width between `MIN_COLUMNS` and `MAX_COLUMNS`. Raises ValueError for anything else."""
    columns = int(text) if text.isascii() and text.isdecimal() else 0
    if not MIN_COLUMNS <= columns <= MAX_COLUMNS:
        raise ValueError(text)
    return columns


def _set(query: Query, option: str, value: str) -> Query:
    """`query` with `option` set to `value`. Raises ValueError when `value` cannot be."""
    if option == "--model":
        if not value.strip():
            raise ValueError(option)
        return replace(query, model=value.strip())
    if option == "--source":
        return replace(query, source=Source(value.lower()))
    if option == "--width":
        return replace(query, columns=parse_columns(value))
    return replace(query, palette=Palette(value.lower()))


def parse_options(words: Sequence[str]) -> Query | None:
    """The report `words` ask for, in any order; None when they make no sense.

    A period (`today`, `7d`, `30d`, `all`), the switches `--52w`, `--plain`, `--json` and
    `--no-cache`, and `--model`, `--source`, `--palette` or `--width` with their value after a
    space or an equals sign.
    """
    query = Query()
    waiting = ""
    try:
        for word in words:
            name, equals, value = word.partition("=")
            if waiting:
                query, waiting = _set(query, waiting, word), ""
            elif name.lower() in _VALUES:
                if equals:
                    query = _set(query, name.lower(), value)
                else:
                    waiting = name.lower()
            elif word.lower() in _SWITCHES:
                query = _SWITCHES[word.lower()](query)
            else:
                query = replace(query, period=Period(word.lower()))
    except ValueError:
        return None
    return None if waiting else query
