"""The reminder's thread: when it starts, what it reads once, and how it ends with the session."""

from __future__ import annotations

import time
import unittest
from unittest import mock

from agylib import update_notice
from agylib.agy_release import Version
from agylib.update_notice import NoticeRecord, UpdateNotifier, notify_updates_in_background
from tests.notice_harness import (
    AGY,
    BUILD,
    NEWER,
    RUNNING,
    SWAPPED,
    WAIT_SECONDS,
    NoticeTest,
)


class BackgroundTest(NoticeTest):
    def test_a_session_without_an_agy_to_watch_starts_nothing(self) -> None:
        self.builds = [None]
        notifier = self.notifier()
        notifier.start()
        notifier.finish()
        self.assertIsNone(notifier._thread)
        self.assertEqual((self.latest_asked, self.disk_asked, self.notifications), (0, 0, []))

    def test_the_version_the_session_started_with_is_what_later_looks_compare_with(self) -> None:
        # What agy was when the session began is what is on disk then; it is read once.
        self.disks = [RUNNING, NEWER]
        notifier = self.notifier()
        notifier.start()
        self.wait_until(lambda: bool(self.notifications))
        self.stop(notifier)
        (message,) = self.notifications
        self.assertIn("重新打开会话", message)
        self.assertIn("本会话启动时是 1.5.25", self.journaled())

    def test_a_session_whose_version_cannot_be_read_is_not_watched(self) -> None:
        self.disks = [None]
        notifier = self.notifier()
        notifier.start()
        self.wait_until(lambda: "读不出来" in self.journaled())
        self.stop(notifier)
        self.assertEqual((self.latest_asked, self.notifications), (0, []))

    def test_a_session_whose_agy_was_swapped_during_the_read_is_not_watched(self) -> None:
        # The version read then may belong to neither build: better no answer than a wrong one.
        self.builds = [BUILD, SWAPPED]
        notifier = self.notifier()
        notifier.start()
        self.wait_until(lambda: "读不出来" in self.journaled())
        self.stop(notifier)
        self.assertEqual((self.latest_asked, self.notifications), (0, []))

    def test_looks_go_on_until_the_session_ends(self) -> None:
        self.latest = RUNNING
        notifier = self.notifier()
        notifier.start()
        self.wait_until(lambda: self.latest_asked >= 3)
        self.stop(notifier)
        asked = self.latest_asked
        self.assertEqual(asked, self.latest_asked)
        self.assertEqual(self.notifications, [])

    def test_the_wait_between_looks_ends_with_the_session(self) -> None:
        self.latest = RUNNING
        notifier = self.notifier(interval=3600.0)
        notifier.start()
        self.wait_until(lambda: self.latest_asked >= 1)
        started = time.monotonic()
        self.stop(notifier)
        self.assertLess(time.monotonic() - started, WAIT_SECONDS)

    def test_a_look_that_breaks_never_reaches_the_session(self) -> None:
        def broken() -> Version | None:
            raise RuntimeError("boom")

        notifier = UpdateNotifier(
            self.journal,
            self.record,
            self.lock_file,
            AGY,
            latest=broken,
            version=self.ask_disk,
            build=self.ask_build,
            auto_update=lambda: True,
            interval=0.01,
        )
        notifier.start()
        self.wait_until(lambda: "boom" in self.journaled())
        self.stop(notifier)
        self.assertEqual(self.notifications, [])

    def test_a_notice_that_cannot_be_remembered_ends_the_watch_instead_of_repeating(self) -> None:
        self.disks = [RUNNING, NEWER]
        notifier = self.notifier()
        with mock.patch.object(self.record, "save", side_effect=OSError("disk full")):
            notifier.start()
            self.wait_until(lambda: "disk full" in self.journaled())
            self.stop(notifier)
        self.assertEqual(self.notifications, [])
        assert notifier._thread is not None
        self.assertFalse(notifier._thread.is_alive())

    def test_the_watch_never_keeps_the_process_alive(self) -> None:
        notifier = self.notifier()
        notifier.start()
        assert notifier._thread is not None
        self.assertTrue(notifier._thread.daemon)
        self.stop(notifier)

    def test_stopping_without_having_started_is_harmless(self) -> None:
        self.notifier().finish()


class InTheBackgroundTest(NoticeTest):
    def test_without_a_record_file_nothing_is_watched(self) -> None:
        with (
            mock.patch.object(update_notice, "UpdateNotifier") as notifier_class,
            notify_updates_in_background(self.journal, AGY, None),
        ):
            pass
        notifier_class.assert_not_called()

    def test_the_watch_runs_beside_the_block_and_ends_with_it(self) -> None:
        with mock.patch.object(update_notice, "UpdateNotifier") as notifier_class:
            notifier = notifier_class.return_value
            with notify_updates_in_background(self.journal, AGY, self.record_file):
                notifier.start.assert_called_once_with()
                notifier.finish.assert_not_called()
            notifier.finish.assert_called_once_with()
        args = notifier_class.call_args.args
        self.assertEqual(args[0], self.journal)
        self.assertEqual(args[2], self.record_file.with_suffix(".lock"))
        self.assertEqual(args[3], AGY)

    def test_the_watch_ends_when_the_block_fails(self) -> None:
        with (
            mock.patch.object(update_notice, "UpdateNotifier") as notifier_class,
            self.assertRaises(RuntimeError),
            notify_updates_in_background(self.journal, AGY, self.record_file),
        ):
            raise RuntimeError("the session broke")
        notifier_class.return_value.finish.assert_called_once_with()

    def test_the_record_is_the_file_it_was_given(self) -> None:
        with (
            mock.patch.object(update_notice, "UpdateNotifier") as notifier_class,
            notify_updates_in_background(self.journal, AGY, self.record_file),
        ):
            pass
        record = notifier_class.call_args.args[1]
        record.save(NEWER)
        self.assertTrue(NoticeRecord(self.record_file).told(NEWER))


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
