"""Editing the account list.

The list is a plain text file, one e-mail per line, replaced atomically so a reader never sees
a half-written list.

[INPUT]
- agylib.account_aliases::forget (POS: 账号别名)
- agylib.account_subscriptions::forget (POS: 账号订阅档案)
- agylib.account_weights::forget (POS: 账号权重)
- agylib.accounts::load_accounts (POS: 账号与槽位仓库)
- agylib.paths::ACCOUNTS_FILE, ROTATION_GROUPS_FILE (POS: 文件路径常量)
- agylib.rotation_groups::forget (POS: 轮换分组)
- agylib.warmup::forget (POS: 额度预热)
[OUTPUT]
- add_account / remove_account: 增删账号（删除时一并移出所在分组、清掉权重、别名、订阅档案与
  预热尝试记录）
[POS] 账号名单编辑。编辑账号列表，文件整体原子替换。
"""

from __future__ import annotations

from pathlib import Path

from agylib import (
    account_aliases,
    account_subscriptions,
    account_weights,
    rotation_groups,
    warmup,
)
from agylib.accounts import load_accounts
from agylib.paths import ACCOUNTS_FILE, ROTATION_GROUPS_FILE


def _write(path: Path, emails: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(".tmp")
    staged.write_text("".join(f"{email}\n" for email in emails), encoding="utf-8")
    staged.replace(path)


def add_account(email: str, accounts_file: Path = ACCOUNTS_FILE) -> bool:
    """Append `email` to the list; False when it was already there."""
    accounts = load_accounts(accounts_file)
    if email in accounts:
        return False
    _write(accounts_file, [*accounts, email])
    return True


def remove_account(
    email: str,
    accounts_file: Path = ACCOUNTS_FILE,
    groups_file: Path = ROTATION_GROUPS_FILE,
    weights_file: Path | None = None,
    aliases_file: Path | None = None,
    subscriptions_file: Path | None = None,
    warmup_file: Path | None = None,
) -> None:
    """Drop `email` from the list, its rotation group, weight, alias, subscription and warmup."""
    accounts = load_accounts(accounts_file)
    if email in accounts:
        _write(accounts_file, [other for other in accounts if other != email])
    rotation_groups.forget(email, accounts_file, groups_file)
    account_weights.forget(email, weights_file)
    account_aliases.forget(email, aliases_file)
    account_subscriptions.forget(email, subscriptions_file)
    if warmup_file is not None:
        warmup.forget(email, warmup_file)
