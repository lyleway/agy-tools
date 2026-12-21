"""agy-who / agy-use: show and switch the live agy account.

[INPUT]
- agylib.account_aliases::email_of, load_aliases (POS: 账号别名)
- agylib.accounts::AccountError, AccountStore, load_accounts (POS: 账号与槽位仓库)
- agylib.cli_quota (POS: 额度概览命令)
[OUTPUT]
- who_main / use_main: 两个命令的入口
[POS] 账号查看与切换命令。agy-who / agy-use：显示和切换当前登录的 agy 账号。
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

from agylib import cli_quota
from agylib.account_aliases import email_of, load_aliases
from agylib.accounts import AccountError, AccountStore, load_accounts

_DEFAULT_DOMAIN = "gmail.com"


def who_main() -> int:
    try:
        email = AccountStore().current_email()
    except AccountError as exc:
        print(exc.for_journal(), file=sys.stderr)
        return 1
    if email is None:
        print("not signed in")
        return 1
    print(email)
    return 0


def _choose(current: str, accounts: Sequence[str]) -> str | None:
    """Numbered menu with the current account first; None when the user cancels."""
    options = [current, *(a for a in accounts if a != current)] if current else list(accounts)
    print(f"选择 agy 账号（当前: {current}）")
    for number, email in enumerate(options, 1):
        print(f"{number}) {email}")
    while True:
        try:
            reply = input("输入序号（q 取消）: ").strip()
        except EOFError:
            return None
        if reply == "q":
            return None
        if reply.isdigit() and 1 <= int(reply) <= len(options):
            return options[int(reply) - 1]
        print("无效选择，请重新输入")


def use_main(argv: Sequence[str]) -> int:
    store = AccountStore()
    try:
        current = store.current_email() or ""
    except AccountError:
        current = ""

    target = argv[0] if argv else _choose(current, load_accounts())
    if target is None:
        print("已取消")
        return 0
    if "@" not in target:
        # An alias names its account; a bare name is otherwise taken for a Gmail address.
        target = email_of(target, load_aliases()) or f"{target}@{_DEFAULT_DOMAIN}"

    if target == current:
        print(f"当前已经是 {target}")
        return cli_quota.main([])

    try:
        with store.locked():
            store.activate(target)
    except AccountError as exc:
        print(exc.for_journal())
        return 1
    print(f"已切换: {target}")
    return cli_quota.main([])
