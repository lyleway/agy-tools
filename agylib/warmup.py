"""Starting the weekly quota countdown of unused Gemini and Claude windows.

A weekly window that has never been used has no reset time, so its countdown never starts.
Sending one minimal request with a model of that family starts both its weekly and 5-hour
windows; the updated reset is read back with `agy usage --json`. Each account and family is
attempted at most once per cooldown, so a failing network does not turn every refresh into a
storm of requests. The shared state also carries the visible warmup state (pending, warming or
warmed) for the account snapshot; a quota changed by the user's own session never writes one.

[INPUT]
- agylib.agy_release::NO_AUTO_UPDATE_ENV (POS: agy 的版本信息)
- agylib.catalog::Model (POS: 每账号模型清单)
- agylib.errors::ProbeCancelledError (POS: 面向用户的错误)
- agylib.paths::WARMUP_FILE (POS: 文件路径常量)
- agylib.probe::run_agy, query_usage (POS: agy 探测运行)
- agylib.probe_home::ProbeHome (POS: 探测专用配置目录)
- agylib.quota::AccountQuota, bucket_key, parse_usage, reset_epoch (POS: 额度模型与解析)
- agylib.ranking::Family, family_model, is_new_weekly_cycle (POS: 额度排序规则)
- agylib.state_file::read_object, update_object (POS: 共享状态文件)
[OUTPUT]
- Attempt / WarmupState / WarmupStatus: 预热状态记录与对界面展示的状态
- load_attempts: 读取状态文件
- pending_families: 尚未预热且不在冷却期内的额度家族
- statuses: 按当前额度算出每个家族的待预热/预热中/已自动预热状态
- warm_unused_weekly: 对未使用的家族发最简请求，并重新读取额度
- forget: 账号移除时清掉它的预热尝试记录
- WARMUP_PROMPT / REQUEST_TIMEOUT_SECONDS / COOLDOWN_SECONDS: 预热请求与冷却参数
[POS] 额度预热。未使用的每周窗口不会自动倒计时：分别用 Gemini 与 Claude 模型发一条最简请求，
      让对应家族的每周窗口开始计时，并重查额度；冷却状态避免重复请求，同时记录可见状态供界面展示。
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from agylib import probe
from agylib.agy_release import NO_AUTO_UPDATE_ENV
from agylib.catalog import Model
from agylib.errors import ProbeCancelledError
from agylib.paths import WARMUP_FILE
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota, bucket_key, parse_usage, reset_epoch
from agylib.ranking import Family, family_model, is_new_weekly_cycle
from agylib.state_file import read_object, update_object

_FAMILIES: tuple[Family, ...] = ("gemini", "claude")
# Minimal turn: one short prompt, just enough to start the quota clocks.
WARMUP_PROMPT = "hi"
_PRINT_TIMEOUT = "30s"
# Longer than agy's own print timeout so a print-mode timeout ends with agy's own verdict.
REQUEST_TIMEOUT_SECONDS = 45.0
# One hour between attempts for the same account and family; a successful warmup makes the
# window active (future reset) and a failed one is retried on the next refresh after this.
COOLDOWN_SECONDS = 3600.0
# A warming record older than this cannot belong to a live request: both family requests and
# their follow-up usage read are bounded by the timeouts above, so a crash never sticks at
# "warming" forever.
WARMING_TTL_SECONDS = 3 * REQUEST_TIMEOUT_SECONDS + 15.0
_STATE_WAIT_SECONDS = 2.0

WarmupStatus = Literal["pending", "warming", "warmed"]
_Phase = Literal["warming", "warmed"]


@dataclass(frozen=True)
class Attempt:
    """One recorded warmup attempt for an account and family."""

    at: float
    phase: _Phase | None = None
    # Epoch seconds of the weekly reset created by a successful warmup.
    reset_at: float | None = None


@dataclass(frozen=True)
class WarmupState:
    """What the interface shows for an account and family; `retry_at` marks a cooldown wait."""

    status: WarmupStatus
    retry_at: float | None = None

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {"status": self.status}
        if self.retry_at is not None:
            data["retry_at"] = self.retry_at
        return data


def _parse_attempt(value: object) -> Attempt | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return Attempt(float(value))
    if not isinstance(value, dict):
        return None
    at = value.get("attempt_at")
    if isinstance(at, bool) or not isinstance(at, int | float):
        return None
    raw_phase = value.get("phase")
    phase: _Phase | None = (
        raw_phase if raw_phase in ("warming", "warmed") else None
    )
    raw_reset = value.get("reset_at")
    reset_at = (
        float(raw_reset)
        if isinstance(raw_reset, int | float) and not isinstance(raw_reset, bool)
        else None
    )
    return Attempt(float(at), phase, reset_at)


def load_attempts(path: Path = WARMUP_FILE) -> dict[str, dict[Family, Attempt]]:
    """The saved warmup attempts by account and family; damaged entries are ignored."""
    state = read_object(path)
    accounts = state.get("accounts") if state is not None else None
    if not isinstance(accounts, dict):
        return {}
    result: dict[str, dict[Family, Attempt]] = {}
    for email, raw_entry in accounts.items():
        if not isinstance(email, str) or not isinstance(raw_entry, dict):
            continue
        attempts: dict[Family, Attempt] = {}
        for family in _FAMILIES:
            attempt = _parse_attempt(raw_entry.get(family))
            if attempt is not None:
                attempts[family] = attempt
        if attempts:
            result[email] = attempts
    return result


def _attempts(state_path: Path, email: str) -> dict[Family, Attempt]:
    return load_attempts(state_path).get(email, {})


def _in_cooldown(at: float | None, now: float) -> bool:
    if at is None:
        return False
    elapsed = now - at
    return 0.0 <= elapsed < COOLDOWN_SECONDS


def pending_families(
    email: str,
    quota: AccountQuota,
    models: Sequence[Model] | None,
    now: float,
    *,
    state_path: Path = WARMUP_FILE,
) -> tuple[Family, ...]:
    """Unused-weekly families with a selectable model that are outside their cooldown."""
    unused = tuple(family for family in _FAMILIES if is_new_weekly_cycle(quota, family, now))
    if not unused:
        return ()
    available = tuple(family for family in unused if family_model(models, family) is not None)
    if not available:
        return ()
    attempts = _attempts(state_path, email)
    pending: list[Family] = []
    for family in available:
        attempt = attempts.get(family)
        if attempt is None or not _in_cooldown(attempt.at, now):
            pending.append(family)
    return tuple(pending)


def _state_for(
    quota: AccountQuota,
    models: Sequence[Model] | None,
    family: Family,
    attempt: Attempt | None,
    now: float,
) -> WarmupState | None:
    if quota.status != "ok":
        return None
    if attempt is not None and attempt.phase == "warming":
        elapsed = now - attempt.at
        if 0.0 <= elapsed < WARMING_TTL_SECONDS:
            return WarmupState("warming")
    weekly = quota.buckets.get(bucket_key(family, "weekly"))
    if (
        attempt is not None
        and attempt.phase == "warmed"
        and attempt.reset_at is not None
        and weekly is not None
    ):
        current_reset = reset_epoch(weekly.reset)
        if (
            current_reset is not None
            and abs(current_reset - attempt.reset_at) < 1.0
            and current_reset > now
        ):
            return WarmupState("warmed")
    if is_new_weekly_cycle(quota, family, now) and family_model(models, family) is not None:
        if attempt is not None and _in_cooldown(attempt.at, now):
            return WarmupState("pending", attempt.at + COOLDOWN_SECONDS)
        return WarmupState("pending")
    return None


def statuses(
    quota: AccountQuota,
    models: Sequence[Model] | None,
    attempts: Mapping[Family, Attempt],
    now: float,
) -> dict[Family, WarmupState]:
    """The visible warmup state of each family that has one; none for user-started windows."""
    states: dict[Family, WarmupState] = {}
    for family in _FAMILIES:
        state = _state_for(quota, models, family, attempts.get(family), now)
        if state is not None:
            states[family] = state
    return states


def _claim(state_path: Path, email: str, family: Family, now: float) -> bool:
    """Record a warming attempt before sending it; False when another attempt is cooling down."""
    claimed = False

    def change(state: dict[str, object]) -> Mapping[str, object]:
        nonlocal claimed
        raw_accounts = state.get("accounts")
        accounts = dict(raw_accounts) if isinstance(raw_accounts, dict) else {}
        raw_entry = accounts.get(email)
        entry = dict(raw_entry) if isinstance(raw_entry, dict) else {}
        previous = _parse_attempt(entry.get(family))
        if previous is not None and _in_cooldown(previous.at, now):
            claimed = False
            return state
        entry[family] = {"attempt_at": now, "phase": "warming"}
        accounts[email] = entry
        claimed = True
        return {**state, "accounts": accounts}

    try:
        updated = update_object(state_path, change, _STATE_WAIT_SECONDS)
    except OSError:
        return False
    return updated and claimed


def _write_record(
    state_path: Path,
    email: str,
    family: Family,
    at: float,
    phase: _Phase | None = None,
    reset_at: float | None = None,
) -> None:
    """Replace this attempt's record only if no newer claim took it over meanwhile."""

    def change(state: dict[str, object]) -> Mapping[str, object]:
        raw_accounts = state.get("accounts")
        accounts = dict(raw_accounts) if isinstance(raw_accounts, dict) else {}
        raw_entry = accounts.get(email)
        entry = dict(raw_entry) if isinstance(raw_entry, dict) else {}
        current = _parse_attempt(entry.get(family))
        if current is None or abs(current.at - at) > 1e-9:
            return state
        record: dict[str, object] = {"attempt_at": at}
        if phase is not None:
            record["phase"] = phase
            if reset_at is not None:
                record["reset_at"] = reset_at
        entry[family] = record
        accounts[email] = entry
        return {**state, "accounts": accounts}

    with contextlib.suppress(OSError):
        update_object(state_path, change, _STATE_WAIT_SECONDS)


def _finish(
    state_path: Path, email: str, family: Family, at: float, reset_at: float | None
) -> None:
    if reset_at is None:
        _write_record(state_path, email, family, at)
    else:
        _write_record(state_path, email, family, at, "warmed", reset_at)


def forget(email: str, path: Path = WARMUP_FILE) -> None:
    """Drop the warmup attempts of `email`, as when the account is removed."""
    state = read_object(path)
    accounts = state.get("accounts") if state is not None else None
    if not isinstance(accounts, dict) or email not in accounts:
        return

    def change(state: dict[str, object]) -> Mapping[str, object]:
        raw_accounts = state.get("accounts")
        accounts = dict(raw_accounts) if isinstance(raw_accounts, dict) else {}
        accounts.pop(email, None)
        return {**state, "accounts": accounts}

    with contextlib.suppress(OSError):
        update_object(path, change, _STATE_WAIT_SECONDS)


def _arguments(model: Model) -> list[str]:
    # Model ids already name their effort level; passing `--effort none` is rejected by agy for
    # models that have no "none" level.
    return [
        "--model",
        model.id,
        "--disable-slash-commands",
        "--print-timeout",
        _PRINT_TIMEOUT,
        "-p",
        WARMUP_PROMPT,
    ]


def warm_unused_weekly(
    email: str,
    home: ProbeHome,
    quota: AccountQuota,
    models: Sequence[Model] | None,
    *,
    now: float,
    cancel: threading.Event | None = None,
    state_path: Path = WARMUP_FILE,
    on_warming: Callable[[Family], None] | None = None,
) -> AccountQuota:
    """Warm every unused weekly family of the account, then re-read its quota if one was sent.

    Runs inside the caller's exclusive hold of `home` (the login is already prepared there).
    The returned quota carries the new resets when the follow-up usage query succeeded; any
    failure leaves the original quota untouched so a warmup problem never marks the account
    failed. Setting `cancel` ends the warmup with ProbeCancelledError. `on_warming` reports a
    family whose request is about to be sent, so the window can show its warming state.
    """
    if quota.status != "ok":
        return quota
    if cancel is not None and cancel.is_set():
        raise ProbeCancelledError
    families = pending_families(email, quota, models, now, state_path=state_path)
    if not families:
        return quota
    claimed: list[Family] = []
    sent: list[Family] = []
    try:
        for family in families:
            if cancel is not None and cancel.is_set():
                raise ProbeCancelledError
            model = family_model(models, family)
            if model is None or not _claim(state_path, email, family, now):
                continue
            claimed.append(family)
            if on_warming is not None:
                on_warming(family)
            result = probe.run_agy(
                home.path,
                _arguments(model),
                REQUEST_TIMEOUT_SECONDS,
                cancel=cancel,
                extra_env={NO_AUTO_UPDATE_ENV: "true"},
                cwd=home.path,
            )
            if (result.outcome == "exited" and result.code == 0) or result.outcome == "timeout":
                sent.append(family)
            else:
                _finish(state_path, email, family, now, None)
        if not sent:
            return quota
        result = probe.query_usage(home.path, cancel)
        if result.outcome != "exited" or result.code != 0:
            for family in sent:
                _finish(state_path, email, family, now, None)
            return quota
        usage = parse_usage(result.stdout)
        if usage is None:
            for family in sent:
                _finish(state_path, email, family, now, None)
            return quota
        new_quota = replace(quota, buckets=usage.buckets(), members=usage.members)
        for family in sent:
            weekly = new_quota.buckets.get(bucket_key(family, "weekly"))
            reset_at = reset_epoch(weekly.reset) if weekly is not None else None
            if (
                reset_at is not None
                and reset_at > now
                and not is_new_weekly_cycle(new_quota, family, now)
            ):
                _finish(state_path, email, family, now, reset_at)
            else:
                _finish(state_path, email, family, now, None)
        return new_quota
    except BaseException:
        for family in claimed:
            _finish(state_path, email, family, now, None)
        raise
