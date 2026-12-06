"""What is watched beside an agy session: the build's check and the newer-agy reminder."""

from __future__ import annotations

import contextlib
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol
from unittest import mock

from agylib import agy_watch
from agylib.agy_watch import watch_agy
from agylib.journal import Journal
from agylib.paths import BUILD_RECORD_FILE, UPDATE_NOTICE_FILE
from tests.tmpdir import TempDirTestCase

AGY = Path("agy")
RECORD_FILE = Path("build-record.json")
NOTICE_FILE = Path("update-notice.json")


class _Watch(Protocol):
    def __call__(self, *args: object) -> contextlib.AbstractContextManager[None]: ...


class WatchAgyTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.events: list[tuple[str, object]] = []
        self.journal = Journal(self.tmp / "journal.log", lambda _message: None)
        for name in ("verify_in_background", "notify_updates_in_background"):
            patch = mock.patch.object(agy_watch, name, side_effect=self.watcher(name))
            patch.start()
            self.addCleanup(patch.stop)

    def watcher(self, name: str) -> _Watch:
        @contextlib.contextmanager
        def watching(*args: object) -> Iterator[None]:
            self.events.append((f"start {name}", args))
            try:
                yield
            finally:
                self.events.append((f"end {name}", None))

        return watching

    def test_both_watches_run_beside_the_block_and_end_with_it(self) -> None:
        with watch_agy(self.journal, AGY, RECORD_FILE, NOTICE_FILE):
            self.events.append(("block", None))
        self.assertEqual(
            self.events,
            [
                ("start verify_in_background", (self.journal, RECORD_FILE)),
                ("start notify_updates_in_background", (self.journal, AGY, NOTICE_FILE)),
                ("block", None),
                ("end notify_updates_in_background", None),
                ("end verify_in_background", None),
            ],
        )

    def test_both_watches_end_when_the_block_fails(self) -> None:
        with (
            self.assertRaises(RuntimeError),
            watch_agy(self.journal, AGY, RECORD_FILE, NOTICE_FILE),
        ):
            raise RuntimeError("the session broke")
        ended = [name for name, _args in self.events if name.startswith("end ")]
        self.assertEqual(ended, ["end notify_updates_in_background", "end verify_in_background"])

    def test_the_files_default_to_the_ones_the_tools_keep(self) -> None:
        with watch_agy(self.journal, AGY):
            pass
        starts = [args for name, args in self.events if name.startswith("start ")]
        self.assertEqual(
            starts,
            [(self.journal, BUILD_RECORD_FILE), (self.journal, AGY, UPDATE_NOTICE_FILE)],
        )

    def test_a_file_left_as_none_is_handed_on_as_none(self) -> None:
        with watch_agy(self.journal, AGY, None, None):
            pass
        starts = [args for name, args in self.events if name.startswith("start ")]
        self.assertEqual(starts, [(self.journal, None), (self.journal, AGY, None)])


if __name__ == "__main__":
    unittest.main()
