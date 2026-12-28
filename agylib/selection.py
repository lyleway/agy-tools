"""Choosing the account to move a session to when the current one is out of quota.

[INPUT]
- agylib.account_weights::DEFAULT_WEIGHT, load_weights (POS: 账号权重)
- agylib.accounts::AccountError, AccountStore, load_accounts (POS: 账号与槽位仓库)
- agylib.catalog::Model, ModelCatalog (POS: 每账号模型清单)
- agylib.quota::AccountQuota, BUCKET_KEYS, BUCKET_LABELS, bucket_pct, reset_epoch
  (POS: 额度模型与解析)
- agylib.refresh::refresh_stale (POS: 额度与清单刷新)
- agylib.rotation_groups::Peers (POS: 轮换分组)
- agylib.usage_cache::Entry, UsageCache (POS: 额度缓存)
[OUTPUT]
- pick_account / Choice / Shortfall / Picker: 选出下一个账号及其剩余额度；都没有额度时说明各账号
  还剩多少；选号函数的类型
- UnjudgedAccountsError: 候选账号没能查清额度
- need_of / Need: 会话模型须由候选账号列出（capable），模型家族用于启动选号，没人能接手时说明原因
- rank / score: 按用户设置的权重、剩余额度与窗口重置紧迫度给候选排序
- weekly_reset_at / expiring_weekly_targets: 周额度重置时刻与即将重置的可切换目标
- Family / family_of: 模型家族（gemini、claude）与模型名所属的家族
[POS] 换号选择。额度用完时选出会话要切到的账号：按所需模型过滤、按权重与额度易腐度排序，查不清时
      据实说明。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple

from agylib.account_weights import DEFAULT_WEIGHT, load_weights
from agylib.accounts import AccountError, AccountStore, load_accounts
from agylib.catalog import Model, ModelCatalog
from agylib.quota import BUCKET_KEYS, BUCKET_LABELS, AccountQuota, bucket_pct, reset_epoch
from agylib.refresh import refresh_stale
from agylib.rotation_groups import Peers
from agylib.usage_cache import Entry, UsageCache

Family = Literal["gemini", "claude"]

# An account must have at least this much left in every bucket of the family it is judged by
# to be worth switching to (same threshold agyq uses to flag an account as low).
MIN_GOOD_PCT = 20
# A weekly window resetting within this many seconds is worth using before it is refreshed.
EXPIRING_WEEKLY_SECONDS = 6 * 3600.0

_FAMILY_KEYS: dict[Family, tuple[str, ...]] = {"gemini": ("gw", "g5"), "claude": ("cw", "c5")}


class Choice(NamedTuple):
    email: str
    pct: int
    # False when this look could not renew the report `pct` comes from: it is the last known value.
    confirmed: bool = True


@dataclass(frozen=True)
class Shortfall:
    """Nobody has quota to take over; `detail` lists what each candidate that was asked showed."""

    detail: str = ""


class UnjudgedAccountsError(AccountError):
    """Nobody took over because candidates could not be judged, not for lack of quota."""


# The shape of `pick_account`: the store, the candidates, the current account, the family
# the quota is judged by (None: all of them) and the signal that gives the choice up.
Picker = Callable[
    [AccountStore, Sequence[str], str, Family | None, threading.Event], Choice | Shortfall
]


def family_of(model_name: str) -> Family | None:
    """Quota family a model draws from; None when the name is unfamiliar."""
    name = model_name.lower()
    if "gemini" in name:
        return "gemini"
    if "claude" in name or "gpt" in name:
        return "claude"
    return None


@dataclass(frozen=True)
class Need:
    """What the session's model asks of the accounts it may move to.

    `capable` keeps the accounts that list the model, if the account it leaves lists it.
    `family` is the model's: a start ranks by it. A switch judges quota by the family of its
    limit (`limit_family`) instead.
    """

    family: Family | None
    model: Model | None = None  # set when the session's model must be kept (see `need_of`)

    @property
    def model_id(self) -> str | None:
        return self.model.id if self.model else None

    @property
    def label(self) -> str:
        return self.model.name if self.model else "所选模型"

    def capable(self, accounts: Sequence[str], catalog: ModelCatalog) -> list[str]:
        """`accounts` that list the model; all of them if it is not held."""
        return [
            email
            for email in accounts
            if self.model is None or catalog.offers(email, self.model.id)
        ]

    def shortage(self, capable: Sequence[str], peers: Peers) -> str:
        """Why nobody could take over, given the `capable` accounts of `peers` that were tried."""
        if peers.group is None:
            return "当前账号没有加入轮换分组，不会自动换号"
        scope = f"分组「{peers.group}」里"
        if not peers.others:
            return f"{scope}没有其它账号，保持当前会话"
        if self.model is not None and not capable:
            return f"{scope}没有其它账号支持 {self.label}，保持当前会话"
        return f"{scope}其余账号额度均不足，保持当前会话"


def need_of(model_id: str, catalog: ModelCatalog, listed_on: Sequence[str]) -> Need:
    """What a session on `model_id` needs from the account it moves to.

    The model is held only when one of `listed_on` lists it. A name agy reports in some other
    form, or an account whose list is unknown, must not block a switch: those sessions move
    exactly as they did before model lists were known.
    """
    listed = next((m for email in listed_on if (m := catalog.find(email, model_id))), None)
    return Need(family_of(model_id), listed)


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
    weekly = quota.buckets.get("gw" if family == "gemini" else "cw")
    if weekly is None or weekly.pct < 0:
        return None
    moment = reset_epoch(weekly.reset)
    return moment if moment is not None and moment > now else None


def expiring_weekly_targets(
    accounts: Sequence[str],
    current: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    now: float,
) -> list[str]:
    """Candidates whose weekly window resets before `current`'s and within six hours.

    Such an account still has a weekly budget that a reset is about to replace; moving an idle
    automatic session there spends it instead of letting the refresh overwrite it. Only accounts
    with at least `MIN_GOOD_PCT` left in the family are offered.
    """
    current_reset = weekly_reset_at(cached.get(current), family, now)
    if current_reset is None:
        return []
    targets: list[str] = []
    for email in accounts:
        if email == current:
            continue
        quota = cached.get(email)
        if quota is None:
            continue
        reset = weekly_reset_at(quota, family, now)
        if reset is None or reset >= current_reset:
            continue
        if reset - now >= EXPIRING_WEEKLY_SECONDS:
            continue
        if score(quota, family, now) < MIN_GOOD_PCT:
            continue
        targets.append(email)
    return targets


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


def rank(
    accounts: Sequence[str],
    exclude: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
    weights: Mapping[str, int],
    *,
    now: float,
) -> list[str]:
    """Candidates ordered by the user's weights, then by quota and how soon it expires, best first.

    The weights are the user's preference (an account without one has the default weight). Among
    accounts the user weighs alike, those with enough last-known quota (`MIN_GOOD_PCT`) come
    before the rest, and within a tier the bottleneck quota per hour until its family's weekly
    window resets goes first: quota a weekly reset would refresh is used while it is still there,
    while an account with more quota and a later weekly reset stays in reserve. Accounts with no
    known weekly deadline keep quota order. The cached order is only a guess that saves queries;
    the fresh report decides. A refused account goes last whatever its weight, rather than away:
    the refusal may have lifted since, and a caller left with no other candidate still needs one.
    """

    def cached_score(email: str) -> int:
        quota = cached.get(email)
        if quota is None:
            return 0
        return -1 if quota.refused else max(score(quota, family, now), 0)

    def order(email: str) -> tuple[bool, int, bool, float, int]:
        quota = cached.get(email)
        quota_score = cached_score(email)
        urgency = _urgency(quota, family, now) if quota is not None else 0.0
        return (
            quota_score < 0,
            -weights.get(email, DEFAULT_WEIGHT),
            quota_score < MIN_GOOD_PCT,
            -urgency,
            -quota_score,
        )

    return sorted((a for a in accounts if a != exclude), key=order)


def _assess(email: str, entry: Entry, family: Family | None, now: float) -> Choice | None:
    """What the newest answers say `email` has left at `now`; None when they cannot be relied on.

    After a failed look the last good report stands in when it showed some quota: nobody uses
    an idle account, so what it showed can only have grown. It cannot make up for a lost login,
    nor for a report of nothing left: the window may have reset since, and this look could not
    tell.
    """
    latest = entry.latest.quota
    if latest.status == "ok":
        return Choice(email, score(latest, family, now))
    if latest.failed and latest.status != "auth_failed" and entry.good is not None:
        remembered = score(entry.good.quota, family, now)
        return Choice(email, remembered, confirmed=False) if remembered > 0 else None
    return None


def _shown(quota: AccountQuota, family: Family | None, now: float) -> str:
    """What `quota` shows in each bucket `family` draws from, as the journal words it."""
    return ", ".join(
        f"{BUCKET_LABELS[key]} {pct}%" if pct >= 0 else f"{BUCKET_LABELS[key]} 无数据"
        for key, pct in _family_pcts(quota, family, now).items()
    )


def pick_account(
    store: AccountStore,
    accounts: Sequence[str],
    current: str,
    family: Family | None,
    cancel: threading.Event,
) -> Choice | Shortfall:
    """First account whose quota is at least MIN_GOOD_PCT, else the best one with any quota.

    "First" is in the order of `rank`: the user's weights before quota. A recent quota report
    stands as it is: nobody is using an idle account, so its quota can only have grown. Anything
    else, a failure or a refusal however recent, is asked for again through the official agy,
    since the network may have changed since; if that fails too, the last good report stands in
    when it showed some quota (`Choice.confirmed` is then False). Candidates are asked one at a
    time and best first, so the session waits for as few answers as possible. When nothing is
    usable and some candidate could not be judged, that is raised: it does not mean every account
    is short of quota. Only when every candidate gave a fresh report showing none is a
    `Shortfall` returned, listing what each showed. Setting `cancel` gives the choice up: the
    question under way is dropped and ProbeCancelledError is raised.
    """
    known = UsageCache.load().last_known()
    listed = load_accounts()
    now = time.time()
    best: Choice | None = None
    unjudged: list[str] = []
    empty: list[str] = []
    for email in rank(accounts, current, known, family, load_weights(), now=now):
        entry = refresh_stale(
            store,
            [email],
            retain_accounts=listed,
            need_report=True,
            with_models=False,
            cancel=cancel,
        ).get(email)
        if entry is None:
            unjudged.append(f"{email}: 没有结果")
            continue
        choice = _assess(email, entry, family, now)
        if choice is None:
            unjudged.append(f"{email}: {entry.latest.quota.status}")
        elif choice.confirmed and choice.pct >= MIN_GOOD_PCT:
            return choice
        elif choice.pct <= 0:
            # Only a fresh report gets here: an old one stands in for a failed look only when it
            # showed some quota.
            empty.append(f"{email}: {_shown(entry.latest.quota, family, now)}")
        elif best is None or choice.pct > best.pct:
            best = choice
    if best is not None:
        return best
    if unjudged:
        raise UnjudgedAccountsError(
            "没能确认其余账号的额度，请检查网络，并在账号管理中查看它们的状态", "; ".join(unjudged)
        )
    return Shortfall("; ".join(empty))
