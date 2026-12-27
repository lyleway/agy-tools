"""An experimental token estimate for Google AI Pro's 5-hour, weekly and derived monthly quota.

agy and Google publish no token allowance: only a remaining fraction per quota window is reported.
The numbers here are fitted from attributed usage and quota readings, using
`W = model_weight × (input + beta × output + gamma × cache_read)` and `C = W / used_fraction`.
The built-in parameters come from the 2026-12-27 calibration (8 samples on Google AI Pro); the
rolling least-squares refit lives in `quota_calibration`. Nothing here is an official quota; only
Gemini Neon and Gemini Helium have calibrated weights.

[INPUT]
- agylib.stats_ledger::Ledger (POS: 用量账本)
- agylib.stats_records::ModelName, unknown_model (POS: 用量记录的含义)
- agylib.stats_scan::BUCKET_MS, Row (POS: 对话库的读取)
- agylib.quota_observations::Observation (POS: 额度观察日志)
[OUTPUT]
- Calibration / default_calibration: 校准参数
- QuotaEstimate / ModelEstimate / WindowEstimate: 实验性每账号额度估算
- estimate / quota_json: 从账本与校准参数算出每个已校准模型的 5h/周/月额度与 JSON 形式
[POS] 额度估算。按经验公式拟合的每账号 token 额度参考，明确标为实验性、非官方。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from agylib.stats_ledger import Ledger
from agylib.stats_scan import Row

PLAN = "Google AI Pro"
DEFAULT_CALIBRATED_AT = "2026-12-27"
DEFAULT_SAMPLES = 8
DEFAULT_BETA = 5.8
DEFAULT_GAMMA = 0.0375
DEFAULT_WEIGHTS: Mapping[str, float] = MappingProxyType(
    {"gemini-4-neon": 1.0, "gemini-4-helium": 0.49}
)
DEFAULT_WINDOWS: Mapping[str, float] = MappingProxyType({"5h": 9_655_969.0, "week": 37_571_765.0})
DEFAULT_RANGES: Mapping[str, tuple[float, float]] = MappingProxyType(
    {"5h": (9_000_909.0, 10_583_507.0), "week": (34_651_885.0, 41_083_953.0)}
)
_MODEL_LABELS = {
    "gemini-4-neon": "Gemini Neon",
    "gemini-4-helium": "Gemini Helium",
}
_WINDOW_NAMES = ("5h", "week")
_MONTH_FACTOR = 30.0 / 7.0


@dataclass(frozen=True, slots=True)
class Calibration:
    beta: float
    gamma: float
    weights: Mapping[str, float]
    windows: Mapping[str, float]
    ranges: Mapping[str, tuple[float, float]]
    samples: int
    calibrated_at: str
    source: str


def default_calibration() -> Calibration:
    return Calibration(
        DEFAULT_BETA,
        DEFAULT_GAMMA,
        DEFAULT_WEIGHTS,
        DEFAULT_WINDOWS,
        DEFAULT_RANGES,
        DEFAULT_SAMPLES,
        DEFAULT_CALIBRATED_AT,
        "built-in",
    )


@dataclass(frozen=True, slots=True)
class WindowEstimate:
    # Model-specific weighted units allowed in this window (input + beta*output + gamma*cache).
    units: float
    low: float
    high: float
    # Equivalent raw tokens using the model's attributed usage mix; None without attributed rows.
    raw: float | None
    raw_low: float | None
    raw_high: float | None


@dataclass(frozen=True, slots=True)
class ModelEstimate:
    model: str
    label: str
    weight: float
    raw_factor: float | None
    windows: Mapping[str, WindowEstimate]


@dataclass(frozen=True, slots=True)
class QuotaEstimate:
    experimental: bool
    plan: str
    calibrated_at: str
    samples: int
    source: str
    beta: float
    gamma: float
    models: tuple[ModelEstimate, ...]
    uncalibrated: tuple[str, ...]


def _window_estimate(
    calibration: Calibration, weight: float, raw_factor: float | None
) -> Mapping[str, WindowEstimate]:
    result: dict[str, WindowEstimate] = {}
    units: dict[str, float] = {}
    lows: dict[str, float] = {}
    highs: dict[str, float] = {}
    for name in _WINDOW_NAMES:
        capacity = calibration.windows[name] / weight
        low, high = calibration.ranges[name]
        low, high = low / weight, high / weight
        units[name], lows[name], highs[name] = capacity, low, high
    units["month"] = units["week"] * _MONTH_FACTOR
    lows["month"] = lows["week"] * _MONTH_FACTOR
    highs["month"] = highs["week"] * _MONTH_FACTOR
    for name in ("5h", "week", "month"):
        raw = units[name] * raw_factor if raw_factor is not None else None
        result[name] = WindowEstimate(
            units[name],
            lows[name],
            highs[name],
            raw,
            lows[name] * raw_factor if raw_factor is not None else None,
            highs[name] * raw_factor if raw_factor is not None else None,
        )
    return result


def estimate(ledger: Ledger, calibration: Calibration | None = None) -> QuotaEstimate:
    """Per-account token-quota estimates for the calibrated models from `ledger`."""
    chosen = calibration or default_calibration()
    labels: dict[str, set[str]] = defaultdict(set)
    raw: dict[str, float] = defaultdict(float)
    metric: dict[str, float] = defaultdict(float)
    for name in ledger.models.values():
        model_key = name.key or name.label
        labels[model_key].add(name.label)
    for entry in ledger.entries.values():
        for block in entry.accounts:
            for item in block.rows:
                key, label = _row_model(ledger, item)
                if key is None:
                    continue
                labels[key].add(label)
                raw[key] += item[3] + item[4] + item[5]
                metric[key] += item[3] + chosen.beta * item[4] + chosen.gamma * item[5]
    models: list[ModelEstimate] = []
    for key, weight in chosen.weights.items():
        if weight <= 0:
            continue
        names = labels.get(key, set())
        display = max(names, key=lambda text: (len(text), text)) if names else ""
        label = display or _MODEL_LABELS.get(key, key)
        factor = raw[key] / metric[key] if metric[key] > 0 else None
        models.append(
            ModelEstimate(
                key,
                label,
                weight,
                factor,
                _window_estimate(chosen, weight, factor),
            )
        )
    calibrated = set(chosen.weights)
    uncalibrated = sorted(
        {
            max(names, key=lambda text: (len(text), text))
            for key, names in labels.items()
            if key not in calibrated and key
        }
    )
    return QuotaEstimate(
        True,
        PLAN,
        chosen.calibrated_at,
        chosen.samples,
        chosen.source,
        chosen.beta,
        chosen.gamma,
        tuple(models),
        tuple(uncalibrated),
    )


def _row_model(ledger: Ledger, item: Row) -> tuple[str | None, str]:
    name = ledger.models.get(item[1])
    if name is None:
        return None, ""
    return (name.key or name.label or None), name.label


def _window_json(window: WindowEstimate) -> dict[str, object]:
    return {
        "units": round(window.units),
        "units_low": round(window.low),
        "units_high": round(window.high),
        "raw": None if window.raw is None else round(window.raw),
        "raw_low": None if window.raw_low is None else round(window.raw_low),
        "raw_high": None if window.raw_high is None else round(window.raw_high),
    }


def quota_json(quota: QuotaEstimate) -> dict[str, object]:
    """The plain JSON values the app, stats JSON and snapshots share."""
    return {
        "experimental": quota.experimental,
        "plan": quota.plan,
        "calibrated_at": quota.calibrated_at,
        "samples": quota.samples,
        "source": quota.source,
        "beta": quota.beta,
        "gamma": quota.gamma,
        "models": [
            {
                "id": model.model,
                "label": model.label,
                "weight": model.weight,
                "windows": {
                    name: _window_json(model.windows[name]) for name in ("5h", "week", "month")
                },
            }
            for model in quota.models
        ],
        "uncalibrated": list(quota.uncalibrated),
    }
