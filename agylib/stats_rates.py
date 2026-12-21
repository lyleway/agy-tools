"""What a million tokens of each model cost, for the estimate the usage statistics show.

agy is paid by a subscription's quota, not by the token, so a cost here is only an estimate: the
tokens used, priced at the public list prices of the model's maker. The built-in prices are a
dated snapshot of those list prices (models.dev, the makers' own entries); no price is ever looked
up on the net. A model is priced only when its id is one of the snapshot's (or an alias the
table names), never by a guess from its name, and a model without a price is counted as such
instead of being priced at zero. The user may price any model themselves in a small file.

[INPUT]
- agylib.stats_records::plain_model_id (POS: 用量记录的含义)
[OUTPUT]
- Rate: 一个模型每百万 token 的价格（输入、输出、缓存读取，美元）
- SNAPSHOT_DATE / SNAPSHOT_SOURCE: 内置价目的日期与出处
- BUILT_IN_RATES: 内置价目
- Prices / load_prices: 内置价目加上用户自定的，以及没能生效的自定条目（或整个读不懂的文件）
- Prices.rate_of: 一个模型的价格；没有则为 None
[POS] 模型价目。费用估算用的单价，只认确定的模型，没有价格就如实说没有。
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from agylib.stats_records import plain_model_id

SNAPSHOT_DATE = "2026-12-20"
SNAPSHOT_SOURCE = "models.dev"

_MAX_INPUT_RATE = 500.0
_MAX_OUTPUT_RATE = 1000.0


@dataclass(frozen=True, slots=True)
class Rate:
    """US dollars per million tokens."""

    input: float
    output: float
    cache_read: float


BUILT_IN_RATES: Mapping[str, Rate] = MappingProxyType(
    {
        "gemini-4-neon": Rate(3.0, 15.0, 0.15),
        "gemini-4-argon": Rate(4.0, 20.0, 0.2),
        "gemini-4-carbon": Rate(4.0, 20.0, 0.2),
        "gemini-4-hydrogen": Rate(1.5, 7.5, 0.075),
        "gemini-helium": Rate(1.5, 7.5, 0.075),
        "gemini-3.8-flash": Rate(1.5, 7.5, 0.15),
        "claude-opus-4-6": Rate(5.0, 25.0, 0.5),
        "claude-opus-5": Rate(5.0, 25.0, 0.5),
        "claude-opus-5-5": Rate(4.0, 20.0, 0.2),
        "claude-sonnet-4-6": Rate(3.0, 15.0, 0.3),
        "claude-sonnet-5": Rate(2.0, 10.0, 0.2),
        "claude-sonnet-5-5": Rate(2.0, 10.0, 0.1),
    }
)

# The ids agy gives a model the makers list under another id.
_ALIASES: Mapping[str, str] = MappingProxyType(
    {
        "gemini-4-helium": "gemini-helium",
        "claude-opus-4-6-thinking": "claude-opus-4-6",
    }
)


@dataclass(frozen=True, slots=True)
class Prices:
    """The prices in force: the user's own first, then the built-in ones."""

    custom: Mapping[str, Rate]
    # The names of the user's entries that were left out because they cannot be right.
    ignored: tuple[str, ...] = ()

    def rate_of(self, key: str) -> Rate | None:
        """The price of the model whose id (without effort level) is `key`; None when unpriced."""
        canonical = _ALIASES.get(key, key)
        for table in (self.custom, BUILT_IN_RATES):
            for name in (key, canonical):
                if name and (rate := table.get(name)) is not None:
                    return rate
        return None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _rate(entry: object) -> Rate | None:
    if not isinstance(entry, dict):
        return None
    input_, output = _number(entry.get("input")), _number(entry.get("output"))
    if input_ is None or output is None:
        return None
    cache_read = input_ if "cache_read" not in entry else _number(entry["cache_read"])
    if cache_read is None or not (0 < input_ <= _MAX_INPUT_RATE and 0 < output <= _MAX_OUTPUT_RATE):
        return None
    return Rate(input_, output, cache_read) if 0 <= cache_read <= input_ * 2 else None


def load_prices(path: Path) -> Prices:
    """The prices in `path` (the user's own) on top of the built-in ones.

    An entry that cannot be right is listed as ignored, and so is a file that exists but cannot
    be read or holds no JSON object (by its own name); a missing file means the user set none.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return Prices({})
    except OSError:
        return Prices({}, (path.name,))
    try:
        raw: object = json.loads(text)
    except ValueError:
        return Prices({}, (path.name,))
    if not isinstance(raw, dict):
        return Prices({}, (path.name,))
    custom: dict[str, Rate] = {}
    ignored: list[str] = []
    for name, entry in raw.items():
        rate = _rate(entry)
        if rate is None or not (key := plain_model_id(str(name).strip())):
            ignored.append(str(name))
        else:
            custom[key] = rate
    return Prices(MappingProxyType(custom), tuple(ignored))
