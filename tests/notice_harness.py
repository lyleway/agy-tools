"""The stand-in world the newer-agy reminder tests run in: versions, builds and files."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from agylib.agy_release import Version
from agylib.build_record import Build
from agylib.journal import Journal
from agylib.update_notice import NoticeRecord, UpdateNotifier
from tests.tmpdir import TempDirTestCase

RUNNING = Version(1, 5, 25)
NEWER = Version(1, 5, 26)
NEWEST = Version(1, 5, 27)
BUILD = Build(10, 20)
SWAPPED = Build(10, 21)
AGY = Path("agy")
WAIT_SECONDS = 10


class NoticeTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.record_file = self.tmp / "state" / "update-notice.json"
        self.record = NoticeRecord(self.record_file)
        self.lock_file = self.tmp / "state" / "update-notice.lock"
        self.journal_file = self.tmp / "journal.log"
        self.notifications: list[str] = []
        self.journal = Journal(self.journal_file, self.notifications.append)
        # The world the stand-ins report. A test changes it between looks; `disks` is read one
        # entry at a time (the last one for good), as an update landing mid-session would show.
        self.latest: Version | None = NEWER
        self.disks: list[Version | None] = [RUNNING]
        self.builds: list[Build | None] = [BUILD]
        self.auto_update = True
        self.latest_asked = 0
        self.disk_asked = 0
        crashes = mock.patch("threading.excepthook")
        self.crashes = crashes.start()
        self.addCleanup(crashes.stop)

    def ask_latest(self) -> Version | None:
        self.latest_asked += 1
        return self.latest

    def ask_disk(self, _agy_bin: Path) -> Version | None:
        self.disk_asked += 1
        return self.disks.pop(0) if len(self.disks) > 1 else self.disks[0]

    def ask_build(self, _agy_bin: Path) -> Build | None:
        return self.builds.pop(0) if len(self.builds) > 1 else self.builds[0]

    def notifier(self, interval: float = 0.01) -> UpdateNotifier:
        return UpdateNotifier(
            self.journal,
            self.record,
            self.lock_file,
            AGY,
            latest=self.ask_latest,
            version=self.ask_disk,
            build=self.ask_build,
            auto_update=lambda: self.auto_update,
            interval=interval,
        )

    def journaled(self) -> str:
        return self.journal_file.read_text(encoding="utf-8") if self.journal_file.exists() else ""

    def wait_until(self, condition: Callable[[], bool]) -> None:
        deadline = time.monotonic() + WAIT_SECONDS
        while not condition():
            if time.monotonic() > deadline:
                self.fail("gave up waiting")
            time.sleep(0.005)

    def stop(self, notifier: UpdateNotifier) -> None:
        notifier.finish()
        assert notifier._thread is not None
        self.assertFalse(notifier._thread.is_alive())
        self.crashes.assert_not_called()
