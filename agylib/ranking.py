"""Pure quota ranking, weekly-expiry policy and target-model rules.

[INPUT]
- agylib.account_weights::DEFAULT_WEIGHT (POS: 账号权重)
- agylib.catalog::Model, ModelCatalog (POS: 每账号模型清单)
- agylib.quota::AccountQuota, BUCKET_KEYS, bucket_pct, reset_epoch (POS: 额度模型与解析)
[OUTPUT]
- Family / family_of / other_family: 模型家族（gemini、claude）及另一家族
- MIN_GOOD_PCT / MIN_TAIL_PCT / EXPIRING_WEEKLY_SECONDS: 可用额度、尾额度与周重置紧急窗口阈值
- DEFAULT_MODEL_IDS / model_for_family / cross_family_models: 跨家族目标模型（默认模型与同家族兜底）
- score / rank / weekly_reset_at / is_new_weekly_cycle / ExpiringPlan / expiring_weekly_plan /
  expiring_weekly_targets / earliest_window_reset: 剩余额度、权重与周重置优先级、临期目标与恢复时刻
[POS] 额度排序规则。按周重置紧急度、用户权重、家族剩余额度与跨家族模型映射算出候选顺序、临期
      目标与恢复时刻。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from agylib.account_weights import DEFAULT_WEIGHT
from agylib.catalog import Model, ModelCatalog
from agylib.quota import BUCKET_KEYS, AccountQuota, bucket_pct, reset_epoch

Family = Literal["gemini", "claude"]

# An account must have at least this much left in every bucket of the family it is judged by
# to be worth switching to (same threshold agyq uses to flag an account as low).
MIN_GOOD_PCT = 20
# A <20% remainder is still swept before its weekly reset when a fresh report confirms it, but
# the last few percent last too little to pay for reopening the conversation and losing its cache.
MIN_TAIL_PCT = 5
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


def model_for_family(email: str, family: Family, catalog: ModelCatalog) -> Model | None:
    """The model to run on `email` for `family`: preferred default, else a listed family model.

    None when the account's list is unknown or it lists no model of the family; an account must
    list the model it is asked to run.
    """
    models = catalog.models(email)
    if models is None:
        return None
    if preferred := catalog.find(email, DEFAULT_MODEL_IDS[family]):
        return preferred
    return next((model for model in models if family_of(model.id) == family), None)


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
    """Accounts whose weekly window resets before the current one's, split by remainder size."""

    good: tuple[str, ...] = ()
    tail: tuple[str, ...] = ()

    @property
    def targets(self) -> tuple[str, ...]:
        """The first stage that has anything: qualified accounts, else the <20% tail."""
        return self.good or self.tail


def expiring_weekly_plan(
    accounts: Sequence[str],
    current: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    now: float,
) -> ExpiringPlan:
    """Expiring same-group weekly targets split into qualified and tail stages.

    The current account's future weekly reset is the reference; when its weekly window is an
    expired/unused new cycle (see `is_new_weekly_cycle`) any future target reset within six hours
    is earlier and safe to move to. Truly unknown or non-ok current reset data moves nothing.
    Qualified targets keep at least `MIN_GOOD_PCT`; the tail stage keeps `MIN_TAIL_PCT` up to
    that threshold so the last few percent are not chased at the cost of cache loss.
    """
    if family is None:
        return ExpiringPlan()
    current_reset = weekly_reset_at(cached.get(current), family, now)
    if current_reset is None and not is_new_weekly_cycle(cached.get(current), family, now):
        return ExpiringPlan()
    good: list[str] = []
    tail: list[str] = []
    for email in accounts:
        if email == current:
            continue
        quota = cached.get(email)
        reset = weekly_reset_at(quota, family, now)
        if reset is None or reset - now >= EXPIRING_WEEKLY_SECONDS:
            continue
        if current_reset is not None and reset >= current_reset:
            continue
        if quota is None:
            continue
        pct = score(quota, family, now)
        if pct >= MIN_GOOD_PCT:
            good.append(email)
        elif pct >= MIN_TAIL_PCT:
            tail.append(email)
    return ExpiringPlan(tuple(good), tuple(tail))


def expiring_weekly_targets(
    accounts: Sequence[str],
    current: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    now: float,
) -> list[str]:
    """Two-stage selection: qualified expiring accounts first, else the freshly confirmed tail."""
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


def _urgency(quota: AccountQuota, family: Family | None, now: float) -> float:
    """Bottleneck quota per hour until the weekly budget holding it resets; 0 without a deadline.

    The bottleneck bucket says how much of the family's budget the account can spend right now;
    the weekly reset is when that budget is refreshed. When the bottleneck spans both families
    (an unfamiliar model), the earliest weekly reset gives the urgency.
    """
    bottleneck = _bottleneck(quota, family, now)
    if bottleneck <= 0:
        return 0.0
    hours: list[float] = []
    for key, pct in _family_pcts(quota, family, now).items():
        if pct != bottleneck:
            continue
        deadline = _weekly_deadline(key, quota, now)
        if deadline is None:
            return 0.0
        hours.append((deadline - now) / 3600.0)
    if not hours:
        return 0.0
    return bottleneck / min(hours)


def _expiring_reset(quota: AccountQuota | None, family: Family | None, now: float) -> float | None:
    """Future weekly reset of `quota` when it lies inside the six-hour expiry window."""
    moment = weekly_reset_at(quota, family, now)
    if moment is None or moment - now >= EXPIRING_WEEKLY_SECONDS:
        return None
    return moment


def rank(
    accounts: Sequence[str],
    exclude: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    weights: Mapping[str, int],
    *,
    now: float,
) -> list[str]:
    """Candidates ordered by expiry urgency, user weight, quota tier and bottleneck urgency.

    Qualified accounts (`>=MIN_GOOD_PCT`) whose weekly reset falls inside the six-hour window
    lead by earliest reset, whatever the user's weight; ties fall back to weight and then
    remaining quota. All other accounts keep the normal weight-first order: weight, qualified
    tier, bottleneck quota per hour until the family's weekly budget refreshes, then more quota
    left. The <20% expiring tail follows non-expiring candidates, ordered by earliest reset then
    weight/quota. Accounts with no known weekly deadline keep quota order. The cached order is
    only a guess that saves queries; the fresh report decides. A refused account goes last
    whatever its weight, rather than away: the refusal may have lifted since, and a caller left
    with no other candidate still needs one.
    """

    def cached_score(email: str) -> int:
        quota = cached.get(email)
        if quota is None:
            return 0
        return -1 if quota.refused else max(score(quota, family, now), 0)

    def order(email: str) -> tuple[bool, int, float, int, int, float, int]:
        quota = cached.get(email)
        quota_score = cached_score(email)
        weight = weights.get(email, DEFAULT_WEIGHT)
        if quota_score < 0:
            return (True, 1, 0.0, 0, 0, 0.0, 0)
        deadline = _expiring_reset(quota, family, now)
        low_tier = 1 if quota_score < MIN_GOOD_PCT else 0
        if deadline is not None and not low_tier:
            # Qualified expiring accounts lead: earliest reset, then weight and quota.
            return (False, 0, deadline, -weight, 0, 0.0, -quota_score)
        if deadline is not None:
            # The <20% tail stays behind qualified/normal candidates but still follows reset order.
            return (False, 2, deadline, -weight, 0, 0.0, -quota_score)
        urgency = _urgency(quota, family, now) if quota is not None else 0.0
        return (False, 1, 0.0, -weight, low_tier, -urgency, -quota_score)

    return sorted((account for account in accounts if account != exclude), key=order)
