"""Pure quota ranking, weekly-expiry policy and target-model rules.

[INPUT]
- agylib.account_weights::DEFAULT_WEIGHT (POS: 账号权重)
- agylib.catalog::Model, ModelCatalog (POS: 每账号模型清单)
- agylib.quota::AccountQuota, BUCKET_KEYS, bucket_pct, reset_epoch (POS: 额度模型与解析)
[OUTPUT]
- Family / family_of / other_family: 模型家族（gemini、claude）及另一家族
- EXPIRING_WEEKLY_SECONDS: 周重置紧急窗口阈值
- DEFAULT_MODEL_IDS / family_model / model_for_family / cross_family_models:
  跨家族目标模型（默认模型与同家族兜底）
- score / rank / weekly_reset_at / is_new_weekly_cycle / ExpiringPlan / expiring_weekly_plan /
  expiring_weekly_targets / earliest_window_reset: 剩余额度、权重、周重置到期顺序、临期目标与恢复
  时刻
[POS] 额度排序规则。按用户权重、周重置到期顺序、家族剩余额度与跨家族模型映射算出候选顺序、
      临期目标与恢复时刻。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from agylib.account_weights import DEFAULT_WEIGHT
from agylib.catalog import Model, ModelCatalog
from agylib.quota import BUCKET_KEYS, AccountQuota, bucket_pct, reset_epoch

Family = Literal["gemini", "claude"]

# A weekly window resetting within this many seconds is worth using before it is refreshed.
EXPIRING_WEEKLY_SECONDS = 6 * 3600.0
# Cross-family moves reopen the conversation on another model; these are the preferred ids, with
# any same-family model listed by the account as the fallback.
DEFAULT_MODEL_IDS: Mapping[Family, str] = {
    "gemini": "gemini-4-neon-xhigh",
    "claude": "claude-sonnet-5-5-high",
}

_FAMILY_KEYS: dict[Family, tuple[str, ...]] = {"gemini": ("gw", "g5"), "claude": ("cw", "c5")}
_WEEKLY_KEYS: dict[Family, str] = {"gemini": "gw", "claude": "cw"}


def family_of(model_name: str) -> Family | None:
    """Quota family a model draws from; None when the name is unfamiliar."""
    name = model_name.lower()
    if "gemini" in name:
        return "gemini"
    if "claude" in name or "gpt" in name:
        return "claude"
    return None


def other_family(family: Family) -> Family:
    """The family on the other side of a cross-family move."""
    return "claude" if family == "gemini" else "gemini"


def family_model(models: Sequence[Model] | None, family: Family) -> Model | None:
    """The model to run on `family` from an account's `models`: default, else first listed one.

    None when the list is unknown or has no model of the family; an account must list the model
    it is asked to run.
    """
    if not models:
        return None
    preferred_id = DEFAULT_MODEL_IDS[family]
    if preferred := next((model for model in models if model.id == preferred_id), None):
        return preferred
    return next((model for model in models if family_of(model.id) == family), None)


def model_for_family(email: str, family: Family, catalog: ModelCatalog) -> Model | None:
    """The model to run on `email` for `family`: preferred default, else a listed family model."""
    return family_model(catalog.models(email), family)


def cross_family_models(
    accounts: Sequence[str], family: Family, catalog: ModelCatalog
) -> dict[str, Model]:
    """Each account in `accounts` that lists a `family` model, mapped to the model to use."""
    resolved: dict[str, Model] = {}
    for email in accounts:
        model = model_for_family(email, family, catalog)
        if model is not None:
            resolved[email] = model
    return resolved


def _family_pcts(quota: AccountQuota, family: Family | None, now: float) -> dict[str, int]:
    """Remaining share of each bucket the family draws from at `now`; -1 without a figure.

    An unfamiliar model is judged by all four buckets: the tightest figure of either family
    counts, the conservative choice.
    """
    keys = _FAMILY_KEYS[family] if family else BUCKET_KEYS
    return {key: bucket_pct(quota.buckets.get(key), now) for key in keys}


def _bottleneck(quota: AccountQuota, family: Family | None, now: float) -> int:
    """Smallest remaining share across the family's buckets; -1 when unusable or unknown."""
    if quota.status != "ok":
        return -1
    return min((pct for pct in _family_pcts(quota, family, now).values() if pct >= 0), default=-1)


def score(quota: AccountQuota, family: Family | None, now: float) -> int:
    """Smallest remaining share across the buckets the report has a figure for; -1 if none.

    A plan may lack a window of some kind (a weekly-only one has no 5-hour window), so a bucket
    without a figure says nothing: it neither limits the account nor rules it out. An account
    that is not usable, or whose report has no figure at all for the family, scores -1. A window
    whose reset time has passed by `now` counts as full.
    """
    return _bottleneck(quota, family, now)


def weekly_reset_at(quota: AccountQuota | None, family: Family | None, now: float) -> float | None:
    """When `quota`'s weekly window for `family` next resets; None when none is known ahead.

    A plan without a weekly window, an unreadable or already passed reset and a report that was
    not read give no future deadline.
    """
    if quota is None or quota.status != "ok" or family is None:
        return None
    weekly = quota.buckets.get(_WEEKLY_KEYS[family])
    if weekly is None or weekly.pct < 0:
        return None
    moment = reset_epoch(weekly.reset)
    return moment if moment is not None and moment > now else None


def is_new_weekly_cycle(quota: AccountQuota | None, family: Family | None, now: float) -> bool:
    """Whether `quota`'s weekly window is an expired/unused new cycle rather than unknown data.

    A window whose reset already passed counts as full again by `now`; an unused weekly window
    has no reset text and is full. Only these two (and only in a readable, healthy report) are
    known to have a fresh cycle ahead, so only these make it safe to switch away from an account
    whose weekly reset otherwise cannot be compared. A missing bucket, a negative figure, an
    unreadable reset or a non-ok report is unknown data and stays unsafe.
    """
    if quota is None or quota.status != "ok" or family is None:
        return False
    weekly = quota.buckets.get(_WEEKLY_KEYS[family])
    if weekly is None or weekly.pct < 0:
        return False
    if weekly.reset == "":
        return bucket_pct(weekly, now) == 100
    moment = reset_epoch(weekly.reset)
    return moment is not None and moment <= now


@dataclass(frozen=True)
class ExpiringPlan:
    """Accounts whose weekly window resets before the current one's."""

    targets: tuple[str, ...] = ()


def expiring_weekly_plan(
    accounts: Sequence[str],
    current: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    now: float,
) -> ExpiringPlan:
    """Expiring same-group weekly targets with usable quota.

    The current account's future weekly reset is the reference; when its weekly window is an
    expired/unused new cycle (see `is_new_weekly_cycle`) any future target reset within six hours
    is earlier and safe to move to. Truly unknown or non-ok current reset data moves nothing.
    Any target with some quota left is included so a small remainder is used before it resets.
    """
    if family is None:
        return ExpiringPlan()
    current_reset = weekly_reset_at(cached.get(current), family, now)
    if current_reset is None and not is_new_weekly_cycle(cached.get(current), family, now):
        return ExpiringPlan()
    targets: list[str] = []
    for email in accounts:
        if email == current:
            continue
        quota = cached.get(email)
        reset = weekly_reset_at(quota, family, now)
        if reset is None or reset - now >= EXPIRING_WEEKLY_SECONDS:
            continue
        if current_reset is not None and reset >= current_reset:
            continue
        if quota is None or score(quota, family, now) <= 0:
            continue
        targets.append(email)
    return ExpiringPlan(tuple(targets))


def expiring_weekly_targets(
    accounts: Sequence[str],
    current: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    now: float,
) -> list[str]:
    """Expiring same-group accounts with any usable quota."""
    return list(expiring_weekly_plan(accounts, current, cached, family, now).targets)


def earliest_window_reset(
    accounts: Sequence[str], cached: Mapping[str, AccountQuota], now: float
) -> float | None:
    """Earliest future reset among every 5-hour and weekly window of `accounts` at `now`.

    Used after every account and family was found out of usable quota, to wake the session as
    soon as any window comes back. Non-ok reports and windows without a readable future reset
    contribute nothing.
    """
    moments: list[float] = []
    for email in accounts:
        quota = cached.get(email)
        if quota is None or quota.status != "ok":
            continue
        for _, keys in _FAMILY_KEYS.items():
            for key in keys:
                bucket = quota.buckets.get(key)
                if bucket is None or bucket.pct < 0:
                    continue
                moment = reset_epoch(bucket.reset)
                if moment is not None and moment > now:
                    moments.append(moment)
    return min(moments) if moments else None


def _weekly_deadline(key: str, quota: AccountQuota, now: float) -> float | None:
    """When the weekly window of `key`'s family resets ahead; None without a known deadline.

    The weekly window is the family's long-term budget, so its reset is what makes remaining
    budget about to be refreshed; a 5-hour window that resets sooner only restores the rate at
    which that budget can be spent. A plan that lists no weekly window falls back to the bucket's
    own reset. A reset that is missing (a window nobody has used), unreadable or already past
    leaves no deadline.
    """
    weekly = quota.buckets.get("gw" if key.startswith("g") else "cw")
    if weekly is not None and weekly.pct >= 0:
        moment = reset_epoch(weekly.reset)
        return moment if moment is not None and moment > now else None
    own = quota.buckets.get(key)
    if own is None:
        return None
    moment = reset_epoch(own.reset)
    return moment if moment is not None and moment > now else None


def _deadline(quota: AccountQuota | None, family: Family | None, now: float) -> float | None:
    """Earliest future weekly reset holding `quota`'s bottleneck; None when none is known.

    For a known family this is the family's weekly reset, falling back to the bottleneck
    window's own reset when the plan lists no usable weekly window. When the family is unknown
    the earliest reset among the bottleneck buckets' families is used.
    """
    if quota is None or quota.status != "ok":
        return None
    pcts = _family_pcts(quota, family, now)
    usable = [pct for pct in pcts.values() if pct >= 0]
    if not usable:
        return None
    bottleneck = min(usable)
    if bottleneck <= 0:
        return None
    moments = [
        moment
        for key, pct in pcts.items()
        if pct == bottleneck
        if (moment := _weekly_deadline(key, quota, now)) is not None
    ]
    return min(moments) if moments else None


def rank(
    accounts: Sequence[str],
    exclude: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    weights: Mapping[str, int],
    *,
    now: float,
) -> list[str]:
    """Candidates ordered by user weight, weekly reset deadline and remaining quota.

    Refused accounts go last whatever their weight or reset. The heavier account goes first,
    then the account whose weekly budget resets earliest (accounts without a known deadline
    last), then the one with more quota left. The deadline is the weekly reset of the bottleneck
    bucket, falling back to that bucket's own reset when the plan lists no usable weekly window.
    Accounts are not split into quota tiers: a small remainder is still used before it resets.
    The cached order is only a guess that saves queries; the fresh report decides. A refused
    account goes last rather than away: the refusal may have lifted since, and a caller left
    with no other candidate still needs one.
    """

    def cached_score(email: str) -> int:
        quota = cached.get(email)
        if quota is None:
            return 0
        return -1 if quota.refused else max(score(quota, family, now), 0)

    def order(email: str) -> tuple[bool, int, bool, float, int]:
        quota = cached.get(email)
        quota_score = cached_score(email)
        if quota_score < 0:
            return (True, 0, True, 0.0, 0)
        weight = weights.get(email, DEFAULT_WEIGHT)
        deadline = _deadline(quota, family, now)
        return (
            False,
            -weight,
            deadline is None,
            deadline if deadline is not None else 0.0,
            -quota_score,
        )

    return sorted((account for account in accounts if account != exclude), key=order)
