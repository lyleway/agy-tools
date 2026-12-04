"""Choosing the account to move a session to when the current one is out of quota.

[INPUT]
- agylib.accounts::AccountStore, load_accounts (POS: 钥匙串槽位与账号仓库)
- agylib.catalog::Model, ModelCatalog (POS: 每账号模型清单)
- agylib.quota::AccountQuota, BUCKET_KEYS (POS: 额度模型与解析)
- agylib.refresh::refresh_stale (POS: 额度与清单刷新)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- pick_account: 选出下一个账号
- need_of / Need: 一次切换所需的模型与家族
- rank / score: 按额度给候选排序
- family_of: 模型名所属的家族
[POS] 换号选择。额度用完时决定会话切到哪个账号：按所需模型过滤候选，跳过已拒绝账号，按家族额度排序。
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple

from agylib.accounts import AccountStore, load_accounts
from agylib.catalog import Model, ModelCatalog
from agylib.quota import BUCKET_KEYS, AccountQuota
from agylib.refresh import refresh_stale
from agylib.usage_cache import UsageCache

Family = Literal["gemini", "claude"]

# An account must have at least this much left in every bucket of the model family
# to be worth switching to (same threshold agyq uses to flag an account as low).
MIN_GOOD_PCT = 20

_FAMILY_KEYS: dict[Family, tuple[str, ...]] = {"gemini": ("gw", "g5"), "claude": ("cw", "c5")}


class Choice(NamedTuple):
    email: str
    pct: int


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

    An account the cache knows to be refused is left out: the refusal follows the account, so a
    asking again would only hear it again while the session waits.
    """

    def cached_score(email: str) -> int:
        quota = cached.get(email)
        return max(score(quota, family), 0) if quota else 0

    def refused(email: str) -> bool:
        quota = cached.get(email)
        return quota is not None and quota.refused

    return sorted(
        (a for a in accounts if a != exclude and not refused(a)), key=lambda a: -cached_score(a)
    )


def pick_account(
    store: AccountStore,
    accounts: Sequence[str],
    current: str,
    family: Family | None,
    cancel: threading.Event,
) -> Choice | None:
    """First account whose quota is above MIN_GOOD_PCT, else the best one with any quota.

    A recent cached answer stands as it is: nobody is using an idle account, so its quota can
    only have grown. Anything older is asked for through the official agy first, one candidate
    at a time and best first, so the session waits for as few answers as possible. Setting
    `cancel` gives the choice up: the question under way is dropped and ProbeCancelledError
    is raised.
    """
    known = UsageCache.load().last_known()
    listed = load_accounts()
    best: Choice | None = None
    for email in rank(accounts, current, known, family):
        entry = refresh_stale(
            store, [email], retain_accounts=listed, with_models=False, cancel=cancel
        ).get(email)
        pct = score(entry.latest.quota, family) if entry is not None else -1
        if pct >= MIN_GOOD_PCT:
            return Choice(email, pct)
        if pct > 0 and (best is None or pct > best.pct):
            best = Choice(email, pct)
    return best
