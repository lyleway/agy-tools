"""Whether supervised sessions show the HUD below agy's own status line.

It is one small file of its own. The HUD is on unless the user switched it off, and the choice
reaches a session when agy is started the next time, which includes every account switch.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.state_file::read_object, replace_object (POS: 共享状态文件)
[OUTPUT]
- is_enabled: 会话是否显示 HUD
- set_enabled: 打开或关闭 HUD
[POS] HUD 开关。只记用户有没有关掉；文件读不了、没有设置过都视为开着。
"""

from __future__ import annotations

from pathlib import Path

from agylib.errors import UserFacingError
from agylib.state_file import read_object, replace_object

_KEY = "enabled"
_NOT_SAVED = "没能保存设置，请确认磁盘可以写入后再试"


def is_enabled(path: Path) -> bool:
    """False only when the file says the user switched the HUD off."""
    return (read_object(path) or {}).get(_KEY) is not False


def set_enabled(path: Path, enabled: bool) -> None:
    """Remember the user's choice."""
    try:
        replace_object(path, {_KEY: enabled})
    except OSError as exc:
        raise UserFacingError(_NOT_SAVED, str(exc)) from exc
