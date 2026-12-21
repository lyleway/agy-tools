"""Whether supervised sessions show what agy-auto adds to agy's own screen.

The HUD below agy's status line and the terminal title each have one small file of their own.
Each is on unless the user switched it off, and the choice reaches a session when agy is started
the next time, which includes every account switch.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.state_file::read_object, replace_object (POS: 共享状态文件)
[OUTPUT]
- is_enabled: 开关文件里的这一项有没有被用户关掉
- set_enabled: 打开或关闭
[POS] 会话显示开关。只记用户有没有关掉；文件读不了、没有设置过都视为开着。
"""

from __future__ import annotations

from pathlib import Path

from agylib.errors import UserFacingError
from agylib.state_file import read_object, replace_object

_KEY = "enabled"
_NOT_SAVED = "没能保存设置，请确认磁盘可以写入后再试"


def is_enabled(path: Path) -> bool:
    """False only when the file says the user switched the feature off."""
    return (read_object(path) or {}).get(_KEY) is not False


def set_enabled(path: Path, enabled: bool) -> None:
    """Remember the user's choice."""
    try:
        replace_object(path, {_KEY: enabled})
    except OSError as exc:
        raise UserFacingError(_NOT_SAVED, str(exc)) from exc
