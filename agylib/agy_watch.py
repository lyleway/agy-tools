"""Everything kept an eye on beside an agy session, so both ways of starting one share it.

[INPUT]
- agylib.build_verifier::verify_in_background (POS: agy 构建的后台自检)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::BUILD_RECORD_FILE, UPDATE_NOTICE_FILE (POS: 文件路径常量)
- agylib.update_notice::notify_updates_in_background (POS: agy 新版本提醒)
[OUTPUT]
- watch_agy: 会话运行期间在后台检查 agy 构建并提醒新版本
[POS] 会话旁的 agy 守望。桌面会话与 agy-auto 共用同一处：检查新构建的钩子契约，并在有新版本时提醒。
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from pathlib import Path

from agylib.build_verifier import verify_in_background
from agylib.journal import Journal
from agylib.paths import BUILD_RECORD_FILE, UPDATE_NOTICE_FILE
from agylib.update_notice import notify_updates_in_background


@contextlib.contextmanager
def watch_agy(
    journal: Journal,
    agy_bin: Path,
    build_record_file: Path | None = BUILD_RECORD_FILE,
    update_notice_file: Path | None = UPDATE_NOTICE_FILE,
) -> Iterator[None]:
    """Judge the installed agy build and watch for a newer one beside the block.

    A file left as None switches that watch off.
    """
    with (
        verify_in_background(journal, build_record_file),
        notify_updates_in_background(journal, agy_bin, update_notice_file),
    ):
        yield
