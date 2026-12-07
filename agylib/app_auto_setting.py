"""The rotation group the Antigravity app moves between by itself, when the user chose one.

It is one small file of its own, apart from the rotation groups the CLI sessions switch within:
choosing a group here never changes what a CLI session does, and the other way round. No group
means the app is never switched on its own, which is how it starts.

[INPUT]
- agylib.rotation_groups::GroupError (POS: 轮换分组)
- agylib.state_file::read_object, replace_object (POS: 共享状态文件)
[OUTPUT]
- load_group: 读出桌面应用自动换号用的分组
- store_group: 选定、或清除这个分组
[POS] 桌面应用自动换号设定。与命令行会话的自动轮换互相独立：只记一个分组名，不改动轮换分组本身；
      没设置就不自动换号。
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from agylib.rotation_groups import GroupError
from agylib.state_file import read_object, replace_object

_KEY = "group"
_NOT_SAVED = "没能保存设置，请确认磁盘可以写入后再试"


def load_group(path: Path) -> str | None:
    """The chosen group; None when none is chosen or the file cannot be read."""
    group = (read_object(path) or {}).get(_KEY)
    return group if isinstance(group, str) and group else None


def store_group(name: str, groups: Iterable[str], path: Path) -> str | None:
    """Choose the group `name` (spelled as the existing group it matches); blank clears it.

    Returns the group chosen now. Only a group that exists can be chosen, so a mistyped name
    never turns the switching on for nobody.
    """
    wanted = " ".join(name.split())
    chosen: str | None = None
    if wanted:
        folded = wanted.casefold()
        chosen = next((group for group in groups if group.casefold() == folded), None)
        if chosen is None:
            raise GroupError(f"没有名为「{wanted}」的分组")
    try:
        replace_object(path, {_KEY: chosen} if chosen else {})
    except OSError as exc:
        raise GroupError(_NOT_SAVED, str(exc)) from exc
    return chosen
