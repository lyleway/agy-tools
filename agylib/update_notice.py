"""Telling the user, once, that a newer agy is out and what they can do about it.

A session keeps the agy it started with. The user can do something about a newer one in two
cases only: it is installed already (reopen the session), or it is not and agy will not install
it itself (update by hand). While agy still installs it by itself there is nothing to do, so the
notice waits for the next look. Each version is announced once, however many sessions run.

[INPUT]
- agylib.agy_release::Version, auto_update_enabled, installed_version, latest_version,
  parse_version (POS: agy 的版本信息)
- agylib.build_record::Build, identify (POS: agy 构建的自检记录)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::UPDATE_NOTICE_FILE (POS: 文件路径常量)
- agylib.state_file::read_object, replace_object, try_exclusive (POS: 共享状态文件)
[OUTPUT]
- NoticeRecord: 记住已经告诉过用户的最新版本
- UpdateNotifier: 会话期间每小时看一次，有用户能做的事时提醒一次
- notify_updates_in_background: 在会话运行期间后台提醒 agy 新版本
[POS] agy 新版本提醒。只在用户真能做点什么（重开会话，或自己更新）时发一条桌面通知，每个版本
      只提醒一次，取不到版本就静默。
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Literal

from agylib.agy_release import (
    Version,
    auto_update_enabled,
    installed_version,
    latest_version,
    parse_version,
)
from agylib.build_record import Build, identify
from agylib.journal import Journal
from agylib.paths import UPDATE_NOTICE_FILE
from agylib.state_file import read_object, replace_object, try_exclusive

# A release a few hours old is soon enough, and one look costs a request for a few hundred bytes.
_INTERVAL_SECONDS = 3600.0
_JOIN_SECONDS = 2.0

Action = Literal["reopen", "update"]
Latest = Callable[[], Version | None]
VersionOf = Callable[[Path], Version | None]
BuildOf = Callable[[Path], Build | None]
AutoUpdate = Callable[[], bool]


def _action(latest: Version, installed: Version, auto_update: bool) -> Action | None:
    """What the user can do about `latest` now; None while agy can be left to install it."""
    if installed >= latest:
        return "reopen"
    return None if auto_update else "update"


class NoticeRecord:
    """The newest agy version the user was told about."""

    def __init__(self, path: Path = UPDATE_NOTICE_FILE) -> None:
        self._path = path

    def told(self, version: Version) -> bool:
        """Whether the user heard of `version`, or of a newer one, already."""
        raw = read_object(self._path)
        text = raw.get("announced") if raw else None
        announced = parse_version(text) if isinstance(text, str) else None
        return announced is not None and announced >= version

    def save(self, version: Version) -> None:
        """Remember that the user heard of `version`. Raises OSError on failure."""
        replace_object(self._path, {"announced": str(version)})


class UpdateNotifier:
    """Looks for a newer agy on a background thread until the session ends."""

    def __init__(
        self,
        journal: Journal,
        record: NoticeRecord,
        lock_file: Path,
        agy_bin: Path,
        *,
        latest: Latest = latest_version,
        version: VersionOf = installed_version,
        build: BuildOf = identify,
        auto_update: AutoUpdate = auto_update_enabled,
        interval: float = _INTERVAL_SECONDS,
    ) -> None:
        self._journal = journal
        self._record = record
        self._lock_file = lock_file
        self._agy_bin = agy_bin
        self._latest = latest
        self._version = version
        self._build = build
        self._auto_update = auto_update
        self._interval = interval
        self._started_with: Build | None = None
        self._unreachable_noted = False
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Begin watching for a newer agy, unless there is no agy to watch."""
        # Taken now, before agy starts: what the session runs is what is on disk at this moment.
        self._started_with = self._build(self._agy_bin)
        if self._started_with is None:
            return
        self._thread = threading.Thread(target=self._run, name="update-notice", daemon=True)
        self._thread.start()

    def finish(self) -> None:
        """Stop watching; a look still under way is dropped."""
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(_JOIN_SECONDS)

    def _run(self) -> None:
        try:
            running = self._running_version()
            if running is None:
                self._journal.record("agy 的版本读不出来，本次会话不检查新版本")
                return
            while True:
                self._look(running)
                if self._cancel.wait(self._interval):
                    return
        except Exception as exc:
            # Beside the session, not part of it: a traceback here would land on the agy screen.
            self._journal.record(f"agy 新版本检查出错：{exc}")

    def _running_version(self) -> Version | None:
        """The version the session started with; None when the file changed while it was read."""
        version = self._version(self._agy_bin)
        return version if self._build(self._agy_bin) == self._started_with else None

    def _look(self, running: Version) -> None:
        latest = self._latest()
        if latest is None:
            self._note_unreachable()
            return
        if latest <= running or self._record.told(latest):
            return
        with try_exclusive(self._lock_file) as alone:
            # One session at a time, and not again for what another one told the user meanwhile.
            if not alone or self._record.told(latest):
                return
            installed = self._version(self._agy_bin)
            if installed is None:
                return
            action = _action(latest, installed, self._auto_update())
            if action is None:
                return
            # Kept first: a notice that cannot be kept would come again at every look.
            self._record.save(latest)
            detail = f"最新 {latest}，本机已装 {installed}，本会话启动时是 {running}"
            if action == "reopen":
                self._journal.alert(f"agy 有新版本 {latest}，重新打开会话即可使用", detail)
            else:
                self._journal.alert(
                    f"agy 有新版本 {latest}，请在终端运行 agy update 更新，再重新打开会话", detail
                )

    def _note_unreachable(self) -> None:
        # Once per session: enough to find out why no notice ever comes, not a line an hour.
        if not self._unreachable_noted:
            self._unreachable_noted = True
            self._journal.record("agy 的最新版本暂时查不到，之后每小时再试")


@contextlib.contextmanager
def notify_updates_in_background(
    journal: Journal, agy_bin: Path, record_file: Path | None = UPDATE_NOTICE_FILE
) -> Iterator[None]:
    """Watch for a newer agy beside whatever runs in the block.

    Without a `record_file` nothing is watched.
    """
    if record_file is None:
        yield
        return
    notifier = UpdateNotifier(
        journal, NoticeRecord(record_file), record_file.with_suffix(".lock"), agy_bin
    )
    notifier.start()
    try:
        yield
    finally:
        notifier.finish()
