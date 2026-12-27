"""Quota readings kept over time, so the local token-quota estimate can be recalibrated.

agy reports only remaining fractions and reset times. Pairing two readings of the same account and
window with the attributed usage between them gives one calibration sample; the readings are kept
in an append-only journal beside the quota cache, shared by the processes that refresh quotas.
Recording is best effort: an unwritable journal never costs a session or a refresh.

[INPUT]
- agylib.paths::QUOTA_OBSERVATIONS_FILE (POS: 文件路径常量)
- agylib.quota::BUCKET_KEYS (POS: 额度模型与解析)
- agylib.state_file::wait_exclusive (POS: 共享状态文件)
[OUTPUT]
- Observation: 一次额度读数
- observations_path: 与新缓存或账本同目录的观察日志位置
- record: 追加一组读数（损坏或不能写时静默放弃）
- load: 读出所有有效读数
[POS] 额度观察日志。按时间记下每个账号每个额度窗口的剩余比例与重置时间，供滚动最小二乘校准。
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from agylib.paths import QUOTA_OBSERVATIONS_FILE
from agylib.quota import BUCKET_KEYS
from agylib.state_file import wait_exclusive

_LOCK_WAIT_SECONDS = 5.0
# The journal is a rolling aid, not a ledger: keep the newest lines once it grows large.
_MAX_BYTES = 512_000
_KEEP_LINES = 3000


@dataclass(frozen=True, slots=True)
class Observation:
    at_ms: int
    account: str
    bucket: str
    remaining: float
    reset: str
    # True when the reading came from a live status payload's exact fraction, not a whole pct.
    exact: bool


def observations_path(path: Path) -> Path:
    """The observation journal beside `path` (the quota cache or the usage ledger)."""
    return path.with_name(QUOTA_OBSERVATIONS_FILE.name)


def record(
    path: Path,
    account: str,
    at_ms: int,
    values: Mapping[str, tuple[float, str]],
    *,
    exact: bool,
) -> None:
    """Append the valid readings in `values` (`{bucket: (remaining, reset)}`); best effort."""
    if not account or at_ms <= 0:
        return
    lines: list[str] = []
    for bucket, (remaining, reset) in values.items():
        if bucket not in BUCKET_KEYS:
            continue
        if isinstance(remaining, bool) or not 0.0 <= float(remaining) <= 1.0:
            continue
        payload = {
            "at_ms": int(at_ms),
            "account": account,
            "bucket": bucket,
            "remaining": round(float(remaining), 9),
            "reset": reset if isinstance(reset, str) else "",
            "exact": bool(exact),
        }
        lines.append(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    if not lines:
        return
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        with wait_exclusive(path.with_suffix(".lock"), _LOCK_WAIT_SECONDS) as held:
            if not held:
                return
            with path.open("a", encoding="utf-8") as handle:
                handle.writelines(lines)
            _prune(path)


def _prune(path: Path) -> None:
    """Keep only the newest lines once the journal grows past its limit."""
    try:
        if path.stat().st_size <= _MAX_BYTES:
            return
        lines = path.read_text(encoding="utf-8").splitlines()[-_KEEP_LINES:]
    except OSError:
        return
    staged = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        staged.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        staged.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            staged.unlink(missing_ok=True)


def _parse(raw: object) -> Observation | None:
    if not isinstance(raw, dict):
        return None
    at_ms, account = raw.get("at_ms"), raw.get("account")
    bucket, remaining = raw.get("bucket"), raw.get("remaining")
    reset, exact = raw.get("reset", ""), raw.get("exact", False)
    if (
        isinstance(at_ms, bool)
        or not isinstance(at_ms, int)
        or at_ms <= 0
        or not isinstance(account, str)
        or not account
        or not isinstance(bucket, str)
        or bucket not in BUCKET_KEYS
        or isinstance(remaining, bool)
        or not isinstance(remaining, int | float)
        or not 0.0 <= float(remaining) <= 1.0
        or not isinstance(reset, str)
        or not isinstance(exact, bool)
    ):
        return None
    return Observation(at_ms, account, bucket, float(remaining), reset, exact)


def load(path: Path) -> tuple[Observation, ...]:
    """Every valid reading in `path`, ordered by time; a missing or damaged file reads as none."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ()
    observations: list[Observation] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            parsed = _parse(json.loads(line))
        except ValueError:
            continue
        if parsed is not None:
            observations.append(parsed)
    observations.sort(key=lambda item: (item.at_ms, item.account, item.bucket))
    return tuple(observations)
