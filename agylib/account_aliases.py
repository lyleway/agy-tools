"""The short names the user gave their accounts: a word to type in place of an e-mail address.

An alias names one account and no two accounts share one, whatever the letter case. Typing
`/swap work` in a session, or `agy-use work`, means the account called `work`.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::ACCOUNT_ALIASES_FILE (POS: 文件路径常量)
- agylib.state_file::read_object, update_object (POS: 共享状态文件)
[OUTPUT]
- MAX_LENGTH: 别名的最大长度
- is_valid: 一个词能不能做别名
- load_aliases: 读取各账号设置过的别名（没设置过的不在其中）
- email_of: 别名对应的账号
- set_alias / forget: 给账号起别名（空串即去掉）、账号移除时一并清掉
- AliasError: 别名不合要求、已被别的账号用了，或没能保存
[POS] 账号别名。用户给账号起的短名字，会话里和命令行里都可以代替邮箱来指定账号。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

from agylib.errors import UserFacingError
from agylib.paths import ACCOUNT_ALIASES_FILE
from agylib.state_file import read_object, update_object

MAX_LENGTH = 32
_SHAPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# An edit is one read and one write of a small file, so another one waits only a moment.
_EDIT_WAIT_SECONDS = 5.0
_RULE = (
    f"别名只能用字母、数字、点、下划线和短横线，以字母或数字开头，最长 {MAX_LENGTH} 个字符，"
    "而且不能全是数字（数字是账号的序号）"
)
_NOT_SAVED = "没能保存账号别名，请确认磁盘可以写入后再试"
_BUSY = "账号别名正在被另一处修改，请稍后再试"


class AliasError(UserFacingError):
    """An alias is not usable, or the aliases could not be saved."""


def is_valid(alias: str) -> bool:
    return (
        len(alias) <= MAX_LENGTH and _SHAPE.fullmatch(alias) is not None and not alias.isdecimal()
    )


def _valid(stored: Mapping[str, object]) -> dict[str, str]:
    return {
        email: alias
        for email, alias in stored.items()
        if isinstance(alias, str) and is_valid(alias)
    }


def load_aliases(path: Path | None = None) -> dict[str, str]:
    """The alias of every account that has one; an entry that is no valid alias is ignored."""
    return _valid(read_object(path or ACCOUNT_ALIASES_FILE) or {})


def email_of(alias: str, aliases: Mapping[str, str]) -> str | None:
    """The account called `alias` (letter case does not matter), if there is one."""
    wanted = alias.lower()
    return next((email for email, given in aliases.items() if given.lower() == wanted), None)


def set_alias(email: str, alias: str, path: Path | None = None) -> str:
    """Call `email` by `alias`, or take its alias away when `alias` is empty.

    Returns the alias now kept ("" for none).
    """
    if alias and not is_valid(alias):
        raise AliasError(_RULE)
    _edit(path or ACCOUNT_ALIASES_FILE, email, alias)
    return alias


def forget(email: str, path: Path | None = None) -> None:
    """Drop the alias of `email`, as when the account is removed."""
    path = path or ACCOUNT_ALIASES_FILE
    if email in load_aliases(path):
        _edit(path, email, "")


def _edit(path: Path, email: str, alias: str) -> None:
    """Replace the alias of `email` ("" removes it); edits take turns so none is lost."""

    def change(stored: dict[str, object]) -> dict[str, str]:
        kept = _valid(stored)
        owner = email_of(alias, kept) if alias else None
        if owner is not None and owner != email:
            raise AliasError(f"别名「{alias}」已经是 {owner} 的了，请换一个")
        others = {other: given for other, given in kept.items() if other != email}
        return {**others, email: alias} if alias else others

    try:
        saved = update_object(path, change, _EDIT_WAIT_SECONDS)
    except OSError as exc:
        raise AliasError(_NOT_SAVED, str(exc)) from exc
    if not saved:
        raise AliasError(_BUSY)
