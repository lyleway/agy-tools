"""Which usage report is asked for: the period, what to include and how to draw it.

The same words are typed in a session (`/stats 7d --model neon`) and given to the terminal
command, so what each of them can be is named here once.

[INPUT]
- (无)
[OUTPUT]
- Period / Source / Palette: 统计的时间范围、来源与热力图配色
- Query: 一份用量报告的全部选项
- parse_options: 把一串词（如 `7d --model neon`）读成选项；读不懂则为 None
[POS] 用量报告的选项。会话里的 /stats 与终端的 agy-core stats 共用同一套词。
"""

from __future__ import annotations

from collections.abc import Sequence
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


@dataclass(frozen=True, slots=True)
class Query:
    period: Period = Period.WEEK
    source: Source = Source.ALL
    # Only the models whose name or id contains this (in any letter case); empty means all.
    model: str = ""
    palette: Palette = Palette.PURPLE
    # Draw the heatmap a full year wide whatever the width of the screen.
    full_year: bool = False


_YEAR_FLAG = "--52w"
_VALUES = ("--model", "--source", "--palette")


def _set(query: Query, option: str, value: str) -> Query:
    """`query` with `option` set to `value`. Raises ValueError when `value` cannot be."""
    if option == "--model":
        if not value.strip():
            raise ValueError(option)
        return replace(query, model=value.strip())
    if option == "--source":
        return replace(query, source=Source(value.lower()))
    return replace(query, palette=Palette(value.lower()))


def parse_options(words: Sequence[str]) -> Query | None:
    """The report `words` ask for, in any order; None when they make no sense.

    A period (`today`, `7d`, `30d`, `all`), `--52w`, and `--model`, `--source` or `--palette` with
    their value after a space or an equals sign.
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
            elif word.lower() == _YEAR_FLAG:
                query = replace(query, full_year=True)
            else:
                query = replace(query, period=Period(word.lower()))
    except ValueError:
        return None
    return None if waiting else query
