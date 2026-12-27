"""Rolling least-squares calibration of the experimental quota estimate from observed quota.

Each pair of quota readings for one account and window, together with the attributed usage between
them, is one sample of `used = W / C`. The fit is bounded and refuses noisy or uncalibrated data,
falling back to the built-in calibration rather than inventing parameters.

[INPUT]
- agylib.quota_estimate::Calibration, default_calibration (POS: 额度估算)
- agylib.quota_observations::Observation (POS: 额度观察日志)
- agylib.stats_ledger::Ledger (POS: 用量账本)
- agylib.stats_scan::BUCKET_MS, Row (POS: 对话库的读取)
[OUTPUT]
- Sample: 两次额度读数之间的一段已归因用量
- build_samples: 把观察日志配成校准样本（含 15 分钟边界按时间分摊）
- fit / calibrate: 有界最小二乘拟合与从观察日志直接校准
[POS] 额度估算的滚动校准。样本足够时拟合 β、缓存权重、Helium 权重与窗口容量，否则沿用内置参数。
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType

from agylib.quota_estimate import Calibration, default_calibration
from agylib.quota_observations import Observation
from agylib.stats_ledger import Ledger
from agylib.stats_scan import BUCKET_MS, Row

_WINDOW_NAMES = ("5h", "week")
_MIN_SAMPLES = 6
_MIN_DROP = 0.02
_EXACT_ERROR = 0.002
_ROUNDED_ERROR = 0.005
_FIT_MARGIN = 0.15
_BOUNDS = {
    "beta": (2.0, 10.0),
    "gamma": (0.005, 0.1),
    "helium": (0.2, 1.0),
}
_BUCKET_WINDOW = {"g5": "5h", "gw": "week"}


@dataclass(frozen=True, slots=True)
class Sample:
    window: str
    used: float
    error: float
    by_model: Mapping[str, tuple[float, float, float]]
    at_ms: int


def _usage_between(
    rows: Sequence[Row],
    ledger: Ledger,
    start_ms: int,
    end_ms: int,
    calibrated: set[str],
) -> dict[str, tuple[float, float, float]] | None:
    """Usage by model in `[start_ms, end_ms)`, prorated at the 15-minute bucket edges.

    None when the interval holds an uncalibrated or unnamed model: mixing it would silently
    distort the fit, so the sample is left out rather than guessed.
    """
    by_model: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for item in rows:
        bucket_start = item[0] * BUCKET_MS
        bucket_end = bucket_start + BUCKET_MS
        overlap = max(0, min(bucket_end, end_ms) - max(bucket_start, start_ms))
        if overlap <= 0:
            continue
        name = ledger.models.get(item[1])
        key = (name.key or name.label) if name is not None else ""
        if not key or key not in calibrated:
            return None
        share = overlap / BUCKET_MS
        values = by_model[key]
        values[0] += item[3] * share
        values[1] += item[4] * share
        values[2] += item[5] * share
    return {key: (values[0], values[1], values[2]) for key, values in by_model.items()}


def build_samples(
    observations: Sequence[Observation], ledger: Ledger, weights: Mapping[str, float]
) -> tuple[Sample, ...]:
    """Pair readings of one account/window with attributed usage between them."""
    if not observations:
        return ()
    rows: dict[str, list[Row]] = defaultdict(list)
    for entry in ledger.entries.values():
        for block in entry.accounts:
            rows[block.account].extend(block.rows)
    grouped: dict[tuple[str, str, str], list[Observation]] = defaultdict(list)
    for observation in observations:
        if observation.bucket in _BUCKET_WINDOW:
            grouped[(observation.account, observation.bucket, observation.reset)].append(
                observation
            )
    calibrated = set(weights)
    samples: list[Sample] = []
    for (account, bucket, _), items in grouped.items():
        ordered = sorted(items, key=lambda item: item.at_ms)
        if not ordered:
            continue
        anchor = ordered[0]
        for current in ordered[1:]:
            drop = anchor.remaining - current.remaining
            if drop < _MIN_DROP or current.at_ms <= anchor.at_ms:
                continue
            usage = _usage_between(
                rows.get(account, ()), ledger, anchor.at_ms, current.at_ms, calibrated
            )
            if not usage:
                anchor = current
                continue
            error = math.hypot(
                _EXACT_ERROR if anchor.exact else _ROUNDED_ERROR,
                _EXACT_ERROR if current.exact else _ROUNDED_ERROR,
            )
            samples.append(
                Sample(
                    _BUCKET_WINDOW[bucket],
                    drop,
                    error,
                    usage,
                    current.at_ms,
                )
            )
            anchor = current
    return tuple(samples)


def _weighted(sample: Sample, beta: float, gamma: float, weights: Mapping[str, float]) -> float:
    total = 0.0
    for key, (input_, output, cache) in sample.by_model.items():
        total += weights[key] * (input_ + beta * output + gamma * cache)
    return total


def _capacities(
    samples: Sequence[Sample], beta: float, gamma: float, weights: Mapping[str, float]
) -> tuple[dict[str, float], float]:
    windows: dict[str, float] = {}
    chi2 = 0.0
    for window in _WINDOW_NAMES:
        group = [sample for sample in samples if sample.window == window]
        if not group:
            continue
        # For fixed model weights, minimising sum(((W/C - used) / error)^2) over C has the
        # closed form C = sum(W^2 / e^2) / sum(W * used / e^2).
        numerator = denominator = 0.0
        terms: list[tuple[float, float, float]] = []
        for sample in group:
            total = _weighted(sample, beta, gamma, weights)
            if total <= 0 or sample.used <= 0 or sample.error <= 0:
                return {}, math.inf
            weight_sq = 1.0 / (sample.error * sample.error)
            terms.append((total, sample.used, sample.error))
            numerator += total * total * weight_sq
            denominator += total * sample.used * weight_sq
        if denominator <= 0 or numerator <= 0:
            return {}, math.inf
        capacity = numerator / denominator
        windows[window] = capacity
        for total, used, error in terms:
            chi2 += ((total / capacity - used) / error) ** 2
    return windows, chi2


def _fit_values(
    samples: Sequence[Sample],
    fallback: Calibration,
) -> tuple[float, float, float, dict[str, float]] | None:
    if len(samples) < _MIN_SAMPLES:
        return None
    present = {sample.window for sample in samples}
    if not present:
        return None
    models = {key for sample in samples for key in sample.by_model}
    fit_helium = "gemini-4-helium" in models
    beta, gamma = fallback.beta, fallback.gamma
    helium = fallback.weights.get("gemini-4-helium", 0.49)

    def objective(b: float, g: float, w9: float) -> tuple[float, dict[str, float]]:
        weights = {"gemini-4-neon": 1.0, "gemini-4-helium": w9}
        if not models <= {"gemini-4-neon", "gemini-4-helium"}:
            return math.inf, {}
        windows, chi2 = _capacities(samples, b, g, weights)
        if not present <= set(windows):
            return math.inf, {}
        return chi2, windows

    best_chi, best_windows = objective(beta, gamma, helium)
    if not math.isfinite(best_chi):
        return None
    steps = {"beta": 0.5, "gamma": 0.01, "helium": 0.05}
    for _ in range(80):
        improved = False
        for name in ("beta", "gamma", "helium"):
            if name == "helium" and not fit_helium:
                continue
            step = steps[name]
            low, high = _BOUNDS[name]
            for sign in (-1.0, 1.0):
                trial = {
                    "beta": beta,
                    "gamma": gamma,
                    "helium": helium,
                }
                value = min(high, max(low, trial[name] + sign * step))
                if value == trial[name]:
                    continue
                trial[name] = value
                chi2, windows = objective(trial["beta"], trial["gamma"], trial["helium"])
                if chi2 + 1e-12 < best_chi:
                    best_chi, best_windows = chi2, windows
                    beta, gamma, helium = trial["beta"], trial["gamma"], trial["helium"]
                    improved = True
                    break
        if not improved:
            for name in steps:
                steps[name] /= 2.0
            if max(steps.values()) < 1e-4:
                break
    if best_chi > 4.0 * len(samples) or not math.isfinite(best_chi):
        return None
    return beta, gamma, helium, best_windows


def fit(samples: Sequence[Sample], fallback: Calibration | None = None) -> Calibration:
    """A bounded least-squares calibration from `samples`; `fallback` when they are too few."""
    if fallback is None:
        fallback = default_calibration()
    fitted = _fit_values(samples, fallback)
    if fitted is None:
        return fallback
    beta, gamma, helium, windows = fitted
    chosen = dict(fallback.windows)
    chosen.update(windows)
    ranges = {
        name: (value * (1.0 - _FIT_MARGIN), value * (1.0 + _FIT_MARGIN))
        for name, value in chosen.items()
    }
    latest = max(sample.at_ms for sample in samples)
    calibrated_at = datetime.fromtimestamp(latest / 1000).date().isoformat()
    return Calibration(
        beta,
        gamma,
        MappingProxyType({"gemini-4-neon": 1.0, "gemini-4-helium": helium}),
        MappingProxyType(chosen),
        MappingProxyType(ranges),
        len(samples),
        calibrated_at,
        "rolling",
    )


def calibrate(
    ledger: Ledger,
    observations: Sequence[Observation],
    fallback: Calibration | None = None,
) -> Calibration:
    """Calibration from recorded observations, or the fallback when no sample is usable."""
    base = fallback or default_calibration()
    samples = build_samples(observations, ledger, base.weights)
    return fit(samples, base) if samples else base
