"""The accounts as a user typing in a session sees them, and how they name one.

[INPUT]
- agylib.account_aliases::load_aliases (POS: 账号别名)
- agylib.account_weights::DEFAULT_WEIGHT, load_weights (POS: 账号权重)
- agylib.accounts::AccountStore, load_accounts (POS: 账号与槽位仓库)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.paths::ACCOUNTS_FILE, MODELS_CACHE, QUOTA_CACHE, ROTATION_GROUPS_FILE (POS: 文件路径常量)
- agylib.rotation_groups::RotationGroups, load_rotation_groups (POS: 轮换分组)
- agylib.usage_cache::AccountView, UsageCache (POS: 额度缓存)
[OUTPUT]
- Roster / AccountRow / load_roster: 全部账号及其分组、权重、别名、额度，与模型清单、数据的新旧
- resolve / Ambiguous: 把用户写的「序号、别名或邮箱片段」对应到账号
[POS] 会话内看到的账号。只读本机已有的文件与钥匙串里有没有登录，不联网、不查额度。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib.account_aliases import load_aliases
from agylib.account_weights import DEFAULT_WEIGHT, load_weights
from agylib.accounts import AccountStore, load_accounts
from agylib.catalog import ModelCatalog
from agylib.paths import ACCOUNTS_FILE, MODELS_CACHE, QUOTA_CACHE, ROTATION_GROUPS_FILE
from agylib.rotation_groups import RotationGroups, load_rotation_groups
from agylib.usage_cache import AccountView, UsageCache


@dataclass(frozen=True)
class AccountRow:
    email: str
    has_login: bool
    group: str | None
    weight: int
    # What the user calls the account; empty when it has no alias.
    alias: str
    # None while the account's quota has never been looked at.
    view: AccountView | None


@dataclass(frozen=True)
class Roster:
    rows: tuple[AccountRow, ...]
    groups: RotationGroups
    catalog: ModelCatalog
    # How old the oldest quota look is; None when no account has one.
    age_seconds: int | None

    def row_of(self, email: str) -> AccountRow | None:
        return next((row for row in self.rows if row.email == email), None)


@dataclass(frozen=True)
class Ambiguous:
    """More than one account fits what the user typed."""

    matches: tuple[AccountRow, ...]


def load_roster(
    store: AccountStore,
    now: float,
    accounts_file: Path = ACCOUNTS_FILE,
    groups_file: Path = ROTATION_GROUPS_FILE,
    cache_path: Path = QUOTA_CACHE,
    catalog_path: Path = MODELS_CACHE,
    weights_file: Path | None = None,
    aliases_file: Path | None = None,
) -> Roster:
    """Every listed account in list order, as the files and the keychain say right now."""
    groups = load_rotation_groups(accounts_file, groups_file)
    weights = load_weights(weights_file)
    aliases = load_aliases(aliases_file)
    cache = UsageCache.load(cache_path)
    emails = load_accounts(accounts_file)
    probed = [email for email in emails if cache.get(email) is not None]
    views = cache.views(probed, now)
    rows = tuple(
        AccountRow(
            email,
            store.backup_raw(email) is not None,
            groups.group_of(email),
            weights.get(email, DEFAULT_WEIGHT),
            aliases.get(email, ""),
            views.get(email),
        )
        for email in emails
    )
    return Roster(
        rows,
        groups,
        ModelCatalog.load(catalog_path),
        cache.age_seconds(probed, now) if probed else None,
    )


def resolve(rows: Sequence[AccountRow], text: str) -> AccountRow | Ambiguous | None:
    """The account `text` names: its number in the list, its alias, its e-mail or part of it.

    None when nothing fits; `Ambiguous` when part of an e-mail fits several.
    """
    wanted = text.strip().lower()
    if not wanted:
        return None
    if wanted.isdecimal():
        position = int(wanted)
        return rows[position - 1] if 1 <= position <= len(rows) else None
    # An alias is typed in full and comes before any part of an e-mail, so it always means its
    # own account (an alias has no "@", so it is never also a whole e-mail).
    if exact := [row for row in rows if wanted in (row.alias.lower(), row.email.lower())]:
        return exact[0]
    partial = tuple(row for row in rows if wanted in row.email.lower())
    if len(partial) > 1:
        return Ambiguous(partial)
    return partial[0] if partial else None
