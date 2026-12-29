"""Rotation groups: the accounts automatic switching moves a session between.

An account is in at most one group, named by the user. A session only moves between the accounts
of its current account's group; an account in no group is used only when chosen by hand. The
assignment is one small JSON file (`{e-mail: group}`), so "takes part" and "with whom" are a single
fact that cannot contradict itself.

[INPUT]
- agylib.accounts::load_accounts (POS: 账号与槽位仓库)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::ACCOUNTS_FILE, ROTATION_GROUPS_FILE (POS: 文件路径常量)
- agylib.state_file::read_object, replace_object, try_exclusive (POS: 共享状态文件)
[OUTPUT]
- RotationGroups / Peers: 各分组及其账号；一个账号可以换到的同组账号
- load_rotation_groups: 读取分组（分组文件不存在时，以 agy-manual-only.txt 定出默认分组的账号，
  写入分组文件后移除该名单）
- assign / forget: 设置或取消一个账号的分组、账号移除时一并清掉
- clean_name: 把用户给的话整理成分组名，不合要求就报错
- GroupError / MAX_NAME_LENGTH / DEFAULT_GROUP: 分组名不合要求或没能保存；默认分组的名字
[POS] 轮换分组。哪些账号互为自动换号的候选：每个账号至多属于一个用户命名的分组，不在任何分组里的账号
      只在用户手动选择时使用。
"""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from agylib.accounts import load_accounts
from agylib.errors import UserFacingError
from agylib.paths import ACCOUNTS_FILE, ROTATION_GROUPS_FILE
from agylib.state_file import read_object, replace_object, try_exclusive

MAX_NAME_LENGTH = 24
# An edit is one read and one write of a small file, so another one waits only a moment.
_EDIT_WAIT_SECONDS = 5.0
_EDIT_POLL_SECONDS = 0.02
# The group accounts land in when nothing says otherwise: the first time the groups are read, and
# when accounts come from another tool that rotated them.
DEFAULT_GROUP = "默认"
_MANUAL_ONLY_NAME = "agy-manual-only.txt"
_NOT_SAVED = "没能保存分组设置，请确认磁盘可以写入后再试"


class GroupError(UserFacingError):
    """A group name is not usable, or the groups could not be saved."""


@dataclass(frozen=True)
class Peers:
    """Where a session on one account may move: the other accounts of that account's group."""

    group: str | None  # None when the account is in no group
    others: tuple[str, ...]


@dataclass(frozen=True)
class RotationGroups:
    """Every group with its accounts in roster order, and the listed accounts that are in none."""

    members: Mapping[str, tuple[str, ...]]
    ungrouped: tuple[str, ...] = ()

    def group_of(self, email: str) -> str | None:
        return next((group for group, emails in self.members.items() if email in emails), None)

    def peers(self, email: str) -> Peers:
        group = self.group_of(email)
        emails = self.members[group] if group is not None else ()
        return Peers(group, tuple(other for other in emails if other != email))

    def rotates(self) -> bool:
        """Whether some group has two accounts, i.e. there is anything to switch between."""
        return any(len(emails) >= 2 for emails in self.members.values())


def _seed(accounts_file: Path, groups_file: Path) -> dict[str, str]:
    """Every listed account the manual-only list, next to the groups file, did not leave out."""
    manual_only = set(load_accounts(groups_file.with_name(_MANUAL_ONLY_NAME)))
    return {
        email: DEFAULT_GROUP for email in load_accounts(accounts_file) if email not in manual_only
    }


def _take_over_manual_only(accounts_file: Path, groups_file: Path) -> None:
    """When there is no groups file yet: seed the `默认` group, then remove `agy-manual-only.txt`.

    It happens under the edit lock and is checked again there, so of several processes starting
    together one does it, and none reads a list another has removed or saves over an edit. The
    manual-only list goes only once the groups file is written; when that cannot be done (the
    disk, or the lock for too long) the same answer is worked out again at the next read.
    """
    if os.path.lexists(groups_file):
        return
    with contextlib.suppress(GroupError), _editing(groups_file):
        if os.path.lexists(groups_file):
            return
        _save(groups_file, _seed(accounts_file, groups_file))
        with contextlib.suppress(OSError):
            groups_file.with_name(_MANUAL_ONLY_NAME).unlink(missing_ok=True)


def _stored(accounts_file: Path, groups_file: Path) -> dict[str, str]:
    """The `{e-mail: group}` on disk. A file that is there but unreadable means no groups.

    Reading it as empty rather than seeding anew keeps accounts that were kept apart from being
    put together by a damaged file. Without any file the seeded answer stands in for it.
    """
    if not os.path.lexists(groups_file):
        return _seed(accounts_file, groups_file)
    stored = read_object(groups_file) or {}
    return {email: group for email, group in stored.items() if isinstance(group, str) and group}


def _save(groups_file: Path, assigned: Mapping[str, str]) -> None:
    try:
        replace_object(groups_file, assigned)
    except OSError as exc:
        raise GroupError(_NOT_SAVED, str(exc)) from exc


@contextlib.contextmanager
def _editing(groups_file: Path) -> Iterator[None]:
    """Edits take turns: two that began from the same file would each save without the other."""
    deadline = time.monotonic() + _EDIT_WAIT_SECONDS
    while True:
        with contextlib.ExitStack() as turn:
            try:
                held = turn.enter_context(try_exclusive(groups_file.with_suffix(".lock")))
            except OSError as exc:
                raise GroupError(_NOT_SAVED, str(exc)) from exc
            if held:
                yield
                return
        if time.monotonic() >= deadline:
            raise GroupError("分组设置正在被另一处修改，请稍后再试")
        time.sleep(_EDIT_POLL_SECONDS)


def _canonical(name: str, existing: Iterable[str]) -> str:
    """`name` spelled as the existing group it matches ignoring case, else as it is."""
    if len(name) > MAX_NAME_LENGTH or not name.isprintable():
        raise GroupError(f"分组名最多 {MAX_NAME_LENGTH} 个字，且不能含有特殊字符")
    folded = name.casefold()
    return next((known for known in existing if known.casefold() == folded), name)


def clean_name(group: str) -> str:
    """`group` as a group name (runs of blanks squeezed); GroupError when it cannot be one."""
    name = " ".join(group.split())
    return _canonical(name, ()) if name else ""


def load_rotation_groups(
    accounts_file: Path = ACCOUNTS_FILE, groups_file: Path = ROTATION_GROUPS_FILE
) -> RotationGroups:
    """The groups of the listed accounts; an assignment to an unlisted account is ignored."""
    _take_over_manual_only(accounts_file, groups_file)
    assigned = _stored(accounts_file, groups_file)
    members: dict[str, list[str]] = {}
    ungrouped: list[str] = []
    for email in load_accounts(accounts_file):
        if (group := assigned.get(email)) is None:
            ungrouped.append(email)
        else:
            members.setdefault(group, []).append(email)
    return RotationGroups(
        {group: tuple(emails) for group, emails in members.items()}, tuple(ungrouped)
    )


def assign(
    email: str,
    group: str,
    accounts_file: Path = ACCOUNTS_FILE,
    groups_file: Path = ROTATION_GROUPS_FILE,
) -> str | None:
    """Put `email` in `group`, or in none when `group` is blank; returns the group it is in now.

    A name that matches an existing group ignoring case joins that group, so two spellings never
    split one group in two.
    """
    name = " ".join(group.split())
    _take_over_manual_only(accounts_file, groups_file)
    with _editing(groups_file):
        assigned = _stored(accounts_file, groups_file)
        if name:
            name = _canonical(name, assigned.values())
            assigned[email] = name
        else:
            assigned.pop(email, None)
        _save(groups_file, assigned)
    return name or None


def forget(
    email: str, accounts_file: Path = ACCOUNTS_FILE, groups_file: Path = ROTATION_GROUPS_FILE
) -> None:
    """Take `email` out of its group, as when the account is removed."""
    _take_over_manual_only(accounts_file, groups_file)
    with _editing(groups_file):
        assigned = _stored(accounts_file, groups_file)
        if assigned.pop(email, None) is not None:
            _save(groups_file, assigned)
