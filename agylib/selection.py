"""Choosing the account to move a session to when the current one is out of quota.

[INPUT]
- agylib.account_weights::load_weights (POS: 账号权重)
- agylib.accounts::AccountError, AccountStore, load_accounts (POS: 账号与槽位仓库)
- agylib.catalog::Model, ModelCatalog (POS: 每账号模型清单)
- agylib.quota::AccountQuota, BUCKET_LABELS, bucket_pct (POS: 额度模型与解析)
- agylib.ranking (POS: 额度排序规则)
- agylib.refresh::refresh_stale (POS: 额度与清单刷新)
- agylib.rotation_groups::Peers (POS: 轮换分组)
- agylib.usage_cache::Entry, UsageCache (POS: 额度缓存)
[OUTPUT]
- pick_account / Choice / Shortfall / Picker: 选出下一个账号及其剩余额度；都没有额度时说明各账号
  还剩多少；选号函数的类型
- UnjudgedAccountsError: 候选账号没能查清额度
- need_of / Need: 会话模型须由候选账号列出（capable），模型家族用于启动选号，没人能接手时说明原因
- 重导出 ranking 的排序、临期与跨家族模型规则：分钟级选择规则只在一处维护
[POS] 换号选择。额度用完时选出会话要切到的账号：按 ranking 规则（6 小时内最早周重置优先，之外
      权重优先）排序，查不清时据实说明；低于 20% 的尾额度只在没有合格候选后才强制重新探测，且只信
      本次确认的报告。
"""

from __future__ import annotations

import threading
import time as time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from agylib.account_weights import load_weights
from agylib.accounts import AccountError, AccountStore, load_accounts
from agylib.catalog import Model, ModelCatalog
from agylib.quota import BUCKET_KEYS, BUCKET_LABELS, AccountQuota, bucket_pct
from agylib.ranking import (
    DEFAULT_MODEL_IDS,
    EXPIRING_WEEKLY_SECONDS,
    MIN_GOOD_PCT,
    MIN_TAIL_PCT,
    ExpiringPlan,
    Family,
    cross_family_models,
    earliest_window_reset,
    expiring_weekly_plan,
    expiring_weekly_targets,
    family_of,
    is_new_weekly_cycle,
    model_for_family,
    other_family,
    rank,
    score,
    weekly_reset_at,
)
from agylib.refresh import refresh_stale
from agylib.rotation_groups import Peers
from agylib.usage_cache import Entry, UsageCache

__all__ = [
    "DEFAULT_MODEL_IDS",
    "EXPIRING_WEEKLY_SECONDS",
    "MIN_GOOD_PCT",
    "MIN_TAIL_PCT",
    "Choice",
    "ExpiringPlan",
    "Family",
    "Need",
    "Picker",
    "Shortfall",
    "UnjudgedAccountsError",
    "cross_family_models",
    "earliest_window_reset",
    "expiring_weekly_plan",
    "expiring_weekly_targets",
    "family_of",
    "is_new_weekly_cycle",
    "model_for_family",
    "need_of",
    "other_family",
    "pick_account",
    "rank",
    "score",
    "weekly_reset_at",
]

_CLOCK_EPSILON = 1e-6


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


def _fresh_report(entry: Entry, started: float, checked_at: float) -> bool:
    """Whether `entry`'s newest report is a healthy answer from this decision's probe.

    A timestamp before `started` is a cached answer (`Choice.confirmed` may still be true); one
    after `checked_at` is a clock-skewed/future report and is never trusted as fresh.
    """
    latest = entry.latest
    if latest.quota.status != "ok":
        return False
    return started - _CLOCK_EPSILON <= latest.at <= checked_at + _CLOCK_EPSILON


def _stale_reason(entry: Entry, checked_at: float) -> str:
    return "额度报告时间异常" if entry.latest.at > checked_at + _CLOCK_EPSILON else "额度报告未刷新"


def _shown(quota: AccountQuota, family: Family | None, now: float) -> str:
    """What `quota` shows in each bucket `family` draws from, as the journal words it."""
    if family == "gemini":
        keys: tuple[str, ...] = ("gw", "g5")
    elif family == "claude":
        keys = ("cw", "c5")
    else:
        keys = BUCKET_KEYS
    return ", ".join(
        f"{BUCKET_LABELS[key]} {pct}%" if pct >= 0 else f"{BUCKET_LABELS[key]} 无数据"
        for key in keys
        for pct in (bucket_pct(quota.buckets.get(key), now),)
    )


def pick_account(
    store: AccountStore,
    accounts: Sequence[str],
    current: str,
    family: Family | None,
    cancel: threading.Event,
) -> Choice | Shortfall:
    """First account whose quota is at least MIN_GOOD_PCT, else the best one with any quota.

    "First" is in the order of `rank`: qualified accounts expiring inside six hours by earliest
    reset first, otherwise the user's weight/qualified tier/weekly urgency/quota. A recent quota
    report stands as it is for qualified accounts; low
    (<MIN_GOOD_PCT) candidates are different: once the whole list has shown no confirmed
    qualified candidate, each low candidate's cached answer is force-probed and only a report
    obtained fresh in this decision is trusted (confirmed=True alone does not mean fresh). This
    keeps a stale low report from sending a session to an account whose remainder was already
    spent, while deferring those extra probes until they can matter. Anything else, a failure or
    a refusal however recent, is asked for again through the official agy. If that fails too,
    the last good report stands in for a qualified account when it showed some quota
    (`Choice.confirmed` is then False); low candidates require a fresh confirmation. Candidates
    are asked one at a time and best first. When nothing is usable and some candidate could not
    be judged, that is raised: it does not mean every account is short of quota. Only when every
    candidate gave a fresh report showing none is a `Shortfall` returned, listing what each
    showed. Setting `cancel` gives the choice up: the question under way is dropped and
    ProbeCancelledError is raised.
    """
    known = UsageCache.load().last_known()
    listed = load_accounts()
    started = time.time()
    now = started
    best: Choice | None = None
    unjudged: list[str] = []
    empty: list[str] = []
    low: list[tuple[str, Entry]] = []

    def ask(email: str, *, force: bool = False) -> Entry | None:
        if force:
            refreshed = refresh_stale(
                store,
                [email],
                retain_accounts=listed,
                force=True,
                need_report=True,
                with_models=False,
                cancel=cancel,
            )
        else:
            refreshed = refresh_stale(
                store,
                [email],
                retain_accounts=listed,
                need_report=True,
                with_models=False,
                cancel=cancel,
            )
        return refreshed.get(email)

    def keep(choice: Choice) -> None:
        nonlocal best
        if best is None or choice.pct > best.pct:
            best = choice

    for email in rank(accounts, current, known, family, load_weights(), now=now):
        entry = ask(email)
        if entry is None:
            unjudged.append(f"{email}: 没有结果")
            continue
        choice = _assess(email, entry, family, now)
        if choice is None:
            unjudged.append(f"{email}: {entry.latest.quota.status}")
            continue
        if choice.pct <= 0:
            # Only a fresh report gets here: an old one stands in for a failed look only when it
            # showed some quota.
            empty.append(f"{email}: {_shown(entry.latest.quota, family, now)}")
            continue
        if choice.confirmed and entry.latest.at > time.time() + _CLOCK_EPSILON:
            unjudged.append(f"{email}: 额度报告时间异常")
            continue
        if choice.confirmed and choice.pct >= MIN_GOOD_PCT:
            return choice
        if choice.pct < MIN_GOOD_PCT:
            low.append((email, entry))
        else:
            keep(choice)

    # No qualified candidate was confirmed: force-probe the stale low candidates now, and accept
    # one only when the fresh report confirms a remainder.
    for email, entry in low:
        current_entry = entry
        if not _fresh_report(entry, started, time.time()):
            probed = ask(email, force=True)
            if probed is None:
                unjudged.append(f"{email}: 没有结果")
                continue
            current_entry = probed
        if current_entry.latest.quota.status != "ok":
            unjudged.append(f"{email}: {current_entry.latest.quota.status}")
            continue
        checked_at = time.time()
        if not _fresh_report(current_entry, started, checked_at):
            unjudged.append(f"{email}: {_stale_reason(current_entry, checked_at)}")
            continue
        choice = _assess(email, current_entry, family, now)
        if choice is None:
            unjudged.append(f"{email}: {current_entry.latest.quota.status}")
            continue
        if choice.confirmed and choice.pct >= MIN_GOOD_PCT:
            return choice
        if choice.pct <= 0:
            empty.append(f"{email}: {_shown(current_entry.latest.quota, family, now)}")
            continue
        keep(choice)
    if best is not None:
        return best
    if unjudged:
        raise UnjudgedAccountsError(
            "没能确认其余账号的额度，请检查网络，并在账号管理中查看它们的状态", "; ".join(unjudged)
        )
    return Shortfall("; ".join(empty))
