"""Record of automatic-switch decisions, plus a desktop alert for those needing the user.

The agy TUI owns the screen while it runs, so the terminal cannot carry a message
mid-session; the journal file and a desktop notification are the channels that still
work then.

[INPUT]
- agylib._platform::desktop_notification (POS: 平台桌面通知)
- agylib.errors::with_detail (POS: 面向用户的错误)
- agylib.paths::JOURNAL_FILE (POS: 文件路径常量)
[OUTPUT]
- Journal: 追加日志并按需通知
- desktop_notification: 发桌面通知
[POS] 切换日志与提醒。记录自动切换的决定，需要用户处理时发桌面通知；两者都不能拖垮会话。
"""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Callable
from pathlib import Path

from agylib import _platform
from agylib.errors import with_detail
from agylib.paths import JOURNAL_FILE

Notifier = Callable[[str], None]

DEFAULT_TITLE = "agy-auto"


def desktop_notification(message: str, title: str = DEFAULT_TITLE) -> None:
    """Best effort: a missing notifier or a denied permission must never break a session."""
    _platform.desktop_notification(message, title)


class Journal:
    def __init__(
        self, path: Path = JOURNAL_FILE, notifier: Notifier = desktop_notification
    ) -> None:
        self._path = path
        self._notifier = notifier

    def record(self, message: str) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"{stamp} [pid {os.getpid()}] {message}\n"
        # A journal that cannot be written must not take the session down with it.
        with contextlib.suppress(OSError):
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line)

    def alert(self, message: str, detail: str = "") -> None:
        """Notify the user of `message`; the journal also keeps the technical `detail`."""
        self.record(with_detail(message, detail))
        self._notifier(message)
