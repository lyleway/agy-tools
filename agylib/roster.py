"""Editing the account list and the automatic-rotation membership.

Both are plain text files, one e-mail per line, replaced atomically so a reader never sees
a half-written list.

[INPUT]
- agylib.accounts::load_accounts (POS: 账号与槽位仓库)
- agylib.paths::ACCOUNTS_FILE, MANUAL_ONLY_FILE (POS: 文件路径常量)
[OUTPUT]
- add_account / remove_account / set_rotation: 增删账号与调整轮换成员
[POS] 账号名单编辑。编辑账号列表与自动轮换名单，文件整体原子替换。
"""

from __future__ import annotations

from pathlib import Path

from agylib.accounts import load_accounts
from agylib.paths import ACCOUNTS_FILE, MANUAL_ONLY_FILE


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
    manual_only_file: Path = MANUAL_ONLY_FILE,
) -> None:
    for path in (accounts_file, manual_only_file):
        emails = load_accounts(path)
        if email in emails:
            _write(path, [other for other in emails if other != email])


def set_rotation(email: str, enabled: bool, manual_only_file: Path = MANUAL_ONLY_FILE) -> None:
    """Let automatic switching use `email` (enabled) or only ever use it when chosen by hand."""
    manual_only = load_accounts(manual_only_file)
    if enabled and email in manual_only:
        _write(manual_only_file, [other for other in manual_only if other != email])
    elif not enabled and email not in manual_only:
        _write(manual_only_file, [*manual_only, email])
