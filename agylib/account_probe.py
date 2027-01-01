"""Asking the official `agy` for one account's quota and model list.

[INPUT]
- agylib.catalog::Model, parse_models (POS: 每账号模型清单)
- agylib.probe::AgyResult, query_models, query_usage (POS: agy 探测运行)
- agylib.probe_home::ProbeHome (POS: 探测专用配置目录)
- agylib.quota::AccountQuota, parse_usage (POS: 额度模型与解析)
[OUTPUT]
- probe_account: 查一个账号的额度与（需要时）模型清单，并在锁内执行可选的预热回调
- usage_of: 只查一个账号的额度并返回 agy 的原始结果
- quota_from_result / models_from_result: 把单次 agy 输出解析为结构化结果
- ProbeResult: 一次探测的额度与模型清单
[POS] 单账号探测。在该账号的私有配置目录里运行官方 agy，把输出判定为额度状态与模型清单，
      并在持锁期间执行调用方的预热回调。
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from typing import NamedTuple

from agylib import probe
from agylib.catalog import Model, parse_models
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota, parse_usage

# A login refresh that dies on a network hiccup makes agy ask for a browser sign-in exactly as a
# revoked login does. Only a second sign-in request in a row is taken as the login being gone.
LOGIN_RETRY_DELAY_SECONDS = 2.0
_REGION_REFUSAL = re.compile(r"not (?:currently )?available in your location")
_VERIFY_URL = re.compile(r"https://accounts\.google\.com/[^\s\"'\\]+")


class ProbeResult(NamedTuple):
    quota: AccountQuota
    models: tuple[Model, ...] | None = None
    models_fetched: bool = False


def quota_from_result(result: AgyResult) -> AccountQuota:
    """Interpret how `agy usage` ended."""
    if result.outcome == "oauth_prompt":
        return AccountQuota("auth_failed")
    if result.outcome == "timeout":
        return AccountQuota("timeout")
    if result.code == 0:
        usage = parse_usage(result.stdout)
        if usage is None:
            return AccountQuota("parse_err")
        return AccountQuota("ok", usage.buckets(), usage.members)
    lowered = result.stderr.lower()
    if _REGION_REFUSAL.search(lowered):
        return AccountQuota("unsupported_region")
    if "not eligible" in lowered:
        verify_match = _VERIFY_URL.search(result.stderr)
        return AccountQuota("ineligible", message=verify_match.group(0) if verify_match else "")
    return AccountQuota("error", message=" ".join(result.stderr.split()))


def models_from_result(result: AgyResult) -> list[Model] | None:
    """The models `agy models` listed, or None when it did not get to list any."""
    if result.outcome != "exited" or result.code != 0:
        return None
    return parse_models(result.stdout) or None


def _usage_with_retry(home: ProbeHome, cancel: threading.Event | None) -> AgyResult:
    result = probe.query_usage(home.path, cancel)
    if result.outcome == "oauth_prompt":
        time.sleep(LOGIN_RETRY_DELAY_SECONDS)
        result = probe.query_usage(home.path, cancel)
    return result


def usage_of(
    home: ProbeHome, login_raw: str, on_wait: Callable[[], None] | None = None
) -> AgyResult:
    """agy's own answer to `usage` for the account behind `login_raw`."""
    with home.exclusive(on_wait):
        home.prepare(login_raw)
        return _usage_with_retry(home, None)


def probe_account(
    home: ProbeHome,
    login_raw: str,
    *,
    models_due: Callable[[AccountQuota], bool],
    warm: Callable[[ProbeHome, AccountQuota, tuple[Model, ...] | None], AccountQuota]
    | None = None,
    on_wait: Callable[[], None] | None = None,
    still_due: Callable[[], bool] | None = None,
    cancel: threading.Event | None = None,
) -> ProbeResult | None:
    """Quota of the account behind `login_raw`, plus its model list when `models_due` says so.

    The quota is known before the list is asked for, so `models_due` can judge the list against
    the models the quota names. `warm`, when given, may run work needing the held home after the
    quota and list are read and returns the quota to report. `still_due` is asked once the home is
    held: another process may have answered while this one waited for it, and then None is
    returned. Setting `cancel` ends the probe with ProbeCancelledError.
    """
    with home.exclusive(on_wait, cancel):
        if still_due is not None and not still_due():
            return None
        home.prepare(login_raw)
        quota = quota_from_result(_usage_with_retry(home, cancel))
        if quota.status != "ok":
            return ProbeResult(quota)
        models: tuple[Model, ...] | None = None
        models_fetched = False
        if models_due(quota):
            fetched = models_from_result(probe.query_models(home.path, cancel))
            models = tuple(fetched) if fetched else None
            models_fetched = True
        if warm is not None:
            quota = warm(home, quota, models)
        return ProbeResult(quota, models, models_fetched)
