"""agy in full screen mode, unless the user's settings already hold a rendering mode.

agy puts the text cursor where the mouse clicks, and selects text with it, only in its
`full screen (altscreen)` rendering mode, which stays off until a setting turns it on. The
desktop app's terminal passes the mouse on to agy, so its sessions start in that mode.

[INPUT] 无项目内依赖
[OUTPUT]
- default_rendering: 一次 agy 运行默认采用的渲染模式设置；用户的设置已选定模式时为空
[POS] 渲染模式默认值。桌面端终端会话默认以全屏渲染启动 agy，用户在 settings.json 里选定的模式优先。
"""

from __future__ import annotations

import json
from pathlib import Path

# agy's `Rendering Mode`. `/config` saves `always` for `full screen (altscreen)` and removes the
# key again for `native terminal (inline)`, so a key that is there is a choice of the user, and
# a missing one is not.
_MODE_KEY = "altScreenMode"
_FULL_SCREEN = "always"


def _holds_mode(settings_file: Path | None) -> bool:
    """Whether `settings_file` names a rendering mode, whichever it is."""
    if settings_file is None:
        return False
    try:
        # `utf-8-sig`: a file saved with a byte order mark is read as agy reads it.
        settings: object = json.loads(settings_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(settings, dict) and _MODE_KEY in settings


def default_rendering(user_settings: Path | None) -> dict[str, str]:
    """The `--settings` entry that starts a run in full screen mode.

    Empty when the user's settings hold a mode, `never` included: it is theirs to keep. An
    unreadable file holds none.
    """
    return {} if _holds_mode(user_settings) else {_MODE_KEY: _FULL_SCREEN}
