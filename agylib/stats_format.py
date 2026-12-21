"""Numbers, money and dates the way a usage report writes them for a Chinese reader.

[INPUT]
- (无)
[OUTPUT]
- count / tokens / money / percent / seconds / speed / short_date: 各种数字、时长与日期的写法
[POS] 用量报告的数字格式。大数用「万」「亿」，让一眼能读出量级。
"""

from __future__ import annotations

from datetime import date

_TEN_THOUSAND = 10_000
_HUNDRED_MILLION = 100_000_000
_WHOLE_SECONDS_FROM = 100
_WHOLE_SPEED_FROM = 10


def _trimmed(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


def count(number: int) -> str:
    """A whole number as is, with thousands separated: 3,412."""
    return f"{number:,}"


def tokens(number: int) -> str:
    """A token count short enough to read at a glance: 3,412 · 2,350 万 · 32.5 亿."""
    if number < _TEN_THOUSAND:
        return count(number)
    wan = round(number / _TEN_THOUSAND, 1)
    if wan < _TEN_THOUSAND:
        return f"{wan:,.0f} 万" if wan >= 1000 else f"{_trimmed(f'{wan:.1f}')} 万"
    return f"{_trimmed(f'{round(number / _HUNDRED_MILLION, 2):,.2f}')} 亿"


def money(dollars: float) -> str:
    if dollars <= 0:
        return "$0"
    if dollars < 0.005:
        return "<$0.01"
    return f"${dollars:,.2f}" if dollars < _TEN_THOUSAND else f"${dollars:,.0f}"


def percent(share: float | None) -> str:
    return "—" if share is None else f"{share * 100:.0f}%"


def seconds(span: float | None) -> str:
    """A wait: 4.2 秒, and whole seconds from 100 on."""
    if span is None:
        return "—"
    shown = round(span, 1)
    return f"{shown:.1f} 秒" if shown < _WHOLE_SECONDS_FROM else f"{shown:.0f} 秒"


def speed(tokens_per_second: float | None) -> str:
    """How fast tokens are written, without its unit: 9.5 · 84."""
    if tokens_per_second is None:
        return "—"
    shown = round(tokens_per_second, 1)
    return f"{shown:.1f}" if shown < _WHOLE_SPEED_FROM else f"{shown:.0f}"


def short_date(day: date) -> str:
    return f"{day.month:02d}-{day.day:02d}"
