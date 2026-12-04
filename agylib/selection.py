"""Choosing the account to move a session to when the current one is out of quota.

[INPUT]
- agylib.accounts::AccountError, AccountStore, load_accounts (POS: 账号与槽位仓库)
- agylib.catalog::Model, ModelCatalog (POS: 每账号模型清单)
- agylib.quota::AccountQuota, BUCKET_KEYS (POS: 额度模型与解析)
- agylib.refresh::refresh_stale (POS: 额度与清单刷新)
- agylib.usage_cache::Entry, UsageCache (POS: 额度缓存)
[OUTPUT]
- pick_account / Choice: 选出下一个账号及其剩余额度
- UnjudgedAccountsError: 候选账号没能查清额度
- need_of / Need: 一次切换所需的模型与家族
- rank / score: 按额度给候选排序
- family_of: 模型名所属的家族
[POS] 换号选择。额度用完时选出会话要切到的账号：按所需模型过滤、按额度排序，查不清时据实说明。
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple

from agylib.accounts import AccountError, AccountStore, load_accounts
from agylib.catalog import Model, ModelCatalog
from agylib.quota import BUCKET_KEYS, AccountQuota
from agylib.refresh import refresh_stale
from agylib.usage_cache import Entry, UsageCache

Family = Literal["gemini", "claude"]

# An account must have at least this much left in every bucket of the model family
# to be worth switching to (same threshold agyq uses to flag an account as low).
MIN_GOOD_PCT = 20

_FAMILY_KEYS: dict[Family, tuple[str, ...]] = {"gemini": ("gw", "g5"), "claude": ("cw", "c5")}


class Choice(NamedTuple):
    email: str
    pct: int
    # False when this look could not renew the report `pct` comes from: it is the last known value.
    confirmed: bool = True


class UnjudgedAccountsError(AccountError):
    """Nobody took over because candidates could not be judged, not for lack of quota."""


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
    """What an account must offer to take over a session: quota of its family, and its model."""

    family: Family | None
    model: Model | None = None  # set when the session's model must be kept (see `need_of`)

    @property
    def model_id(self) -> str | None:
        return self.model.id if self.model else None

    @property
    def label(self) -> str:
        return self.model.name if self.model else "所选模型"

    def capable(
        self, accounts: Sequence[str], catalog: ModelCatalog, exclude: str = ""
    ) -> list[str]:
        """`accounts` other than `exclude` that list the model; all of them if it is not held."""
        return [
            email
            for email in accounts
            if email != exclude and (self.model is None or catalog.offers(email, self.model.id))
        ]

    def shortage(self, capable: Sequence[str]) -> str:
        """Why nobody could take over, given the `capable` accounts that were tried."""
        if self.model is not None and not capable:
            return f"没有其它账号支持 {self.label}，保持当前会话"
        return "其余账号额度均不足，保持当前会话"


def need_of(model_id: str, catalog: ModelCatalog, listed_on: Sequence[str]) -> Need:
    """What a session on `model_id` needs from the account it moves to.

    The model is held only when one of `listed_on` lists it. A name agy reports in some other
    form, or an account whose list is unknown, must not block a switch: those sessions move
    exactly as they did before model lists were known.
    """
    listed = next((m for email in listed_on if (m := catalog.find(email, model_id))), None)
    return Need(family_of(model_id), listed)


def score(quota: AccountQuota, family: Family | None) -> int:
    """Smallest remaining share across the family's buckets; -1 if unusable or unknown.

    An unfamiliar model is judged by all four buckets, the conservative choice.
    """
    if quota.status != "ok":
        return -1
    keys = _FAMILY_KEYS[family] if family else BUCKET_KEYS
    pcts = [quota.buckets[key].pct if key in quota.buckets else -1 for key in keys]
    return -1 if min(pcts) < 0 else min(pcts)


def rank(
    accounts: Sequence[str],
    exclude: str,
    cached: Mapping[str, AccountQuota],
    family: Family | None,
) -> list[str]:
    """Candidates ordered by last-known quota, best first (cache order only saves queries).

    A refused account goes last rather than away: the refusal may have lifted since, and a
    caller left with no other candidate still needs one.
    """

    def cached_score(email: str) -> int:
        quota = cached.get(email)
        if quota is None:
            return 0
        return -1 if quota.refused else max(score(quota, family), 0)

    return sorted((a for a in accounts if a != exclude), key=lambda a: -cached_score(a))


def _assess(email: str, entry: Entry | None, family: Family | None) -> Choice | None:
    """What the newest answers say `email` has left; None when they cannot be relied on.

    After a failed look the last good report stands in when it showed some quota: nobody uses
    an idle account, so what it showed can only have grown. It cannot make up for a lost login,
    nor for a report of nothing left: the window may have reset since, and this look could not
    tell.
    """
    if entry is None:
        return None
    latest = entry.latest.quota
    if latest.status == "ok":
        return Choice(email, score(latest, family))
    if latest.failed and latest.status != "auth_failed" and entry.good is not None:
        remembered = score(entry.good.quota, family)
        return Choice(email, remembered, confirmed=False) if remembered > 0 else None
    return None


def pick_account(
    store: AccountStore,
    accounts: Sequence[str],
    current: str,
    family: Family | None,
    cancel: threading.Event,
) -> Choice | None:
    """First account whose quota is above MIN_GOOD_PCT, else the best one with any quota.

    A recent quota report stands as it is: nobody is using an idle account, so its quota can
    only have grown. Anything else, a failure or a refusal however recent, is asked for again
    through the official agy, since the network may have changed since; if that fails too, the
    last good report stands in when it showed some quota (`Choice.confirmed` is then False).
    Candidates are asked one at a time and best first, so the session waits for as few answers
    as possible. When nothing is usable and some candidate could not be judged, that is raised
    instead of returning None: it does not mean every account is short of quota. Setting
    `cancel` gives the choice up: the question under way is dropped and ProbeCancelledError is
    raised.
    """
    known = UsageCache.load().last_known()
    listed = load_accounts()
    best: Choice | None = None
    unjudged: list[str] = []
    for email in rank(accounts, current, known, family):
        entry = refresh_stale(
            store,
            [email],
            retain_accounts=listed,
            need_report=True,
            with_models=False,
            cancel=cancel,
        ).get(email)
        choice = _assess(email, entry, family)
        if choice is None:
            why = entry.latest.quota.status if entry is not None else "没有结果"
            unjudged.append(f"{email}: {why}")
        elif choice.confirmed and choice.pct >= MIN_GOOD_PCT:
            return choice
        elif choice.pct > 0 and (best is None or choice.pct > best.pct):
            best = choice
    if best is None and unjudged:
        raise UnjudgedAccountsError(
            "没能确认其余账号的额度，请检查网络，并在账号管理中查看它们的状态", "; ".join(unjudged)
        )
    return best
