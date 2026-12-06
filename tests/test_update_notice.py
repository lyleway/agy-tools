"""The reminder that a newer agy is out: only when the user can act on it, and only once."""

from __future__ import annotations

import unittest
from unittest import mock

from agylib.agy_release import Version
from agylib.state_file import try_exclusive
from agylib.update_notice import NoticeRecord, UpdateNotifier
from tests.notice_harness import (
    AGY,
    NEWER,
    NEWEST,
    RUNNING,
    NoticeTest,
)


class WhatTheUserCanDoTest(NoticeTest):
    """One look at a time: what each situation leads to."""

    def test_a_newer_agy_already_installed_means_reopening_the_session(self) -> None:
        for auto_update in (True, False):
            with self.subTest(auto_update=auto_update):
                self.record_file.unlink(missing_ok=True)
                self.notifications.clear()
                self.auto_update = auto_update
                self.disks = [NEWER]
                self.notifier()._look(RUNNING)
                (message,) = self.notifications
                self.assertIn(str(NEWER), message)
                self.assertIn("重新打开会话", message)
                self.assertNotIn("agy update", message)

    def test_a_newer_agy_not_installed_and_not_updating_itself_means_updating_by_hand(self) -> None:
        self.auto_update = False
        self.notifier()._look(RUNNING)
        (message,) = self.notifications
        self.assertIn(str(NEWER), message)
        self.assertIn("agy update", message)
        self.assertIn("重新打开会话", message)

    def test_a_newer_agy_not_installed_but_updating_itself_is_waited_for(self) -> None:
        notifier = self.notifier()
        notifier._look(RUNNING)
        self.assertEqual(self.notifications, [])
        self.assertFalse(self.record.told(NEWER))
        # The update lands before the next look: now there is something to do.
        self.disks = [NEWER]
        notifier._look(RUNNING)
        (message,) = self.notifications
        self.assertIn("重新打开会话", message)

    def test_the_newest_agy_being_the_one_running_is_no_news(self) -> None:
        for latest in (RUNNING, Version(1, 5, 24), Version(1, 4, 99), Version(0, 9, 9)):
            with self.subTest(latest=latest):
                self.latest = latest
                self.notifier()._look(RUNNING)
        self.assertEqual((self.notifications, self.disk_asked), ([], 0))
        self.assertFalse(self.record_file.exists())

    def test_a_manifest_that_cannot_be_read_is_no_news_and_noted_once(self) -> None:
        self.latest = None
        notifier = self.notifier()
        for _ in range(3):
            notifier._look(RUNNING)
        self.assertEqual((self.notifications, self.disk_asked), ([], 0))
        self.assertEqual(self.journaled().count("暂时查不到"), 1)
        self.assertFalse(self.record_file.exists())

    def test_the_installed_version_being_unreadable_is_no_news_until_it_is_readable(self) -> None:
        notifier = self.notifier()
        self.disks = [None]
        notifier._look(RUNNING)
        self.assertEqual(self.notifications, [])
        self.assertFalse(self.record.told(NEWER))
        self.disks = [NEWER]
        notifier._look(RUNNING)
        self.assertEqual(len(self.notifications), 1)

    def test_the_numbers_behind_a_notice_are_for_the_journal_not_the_user(self) -> None:
        self.disks = [NEWER]
        self.notifier()._look(RUNNING)
        (message,) = self.notifications
        self.assertNotIn(str(RUNNING), message)
        self.assertIn("最新 1.5.26，本机已装 1.5.26，本会话启动时是 1.5.25", self.journaled())


class OnceTest(NoticeTest):
    def setUp(self) -> None:
        super().setUp()
        self.disks = [NEWER]

    def test_a_version_is_announced_once_however_often_it_is_seen(self) -> None:
        notifier = self.notifier()
        for _ in range(4):
            notifier._look(RUNNING)
        self.assertEqual(len(self.notifications), 1)

    def test_a_version_is_announced_once_across_sessions(self) -> None:
        self.notifier()._look(RUNNING)
        other_session = UpdateNotifier(
            self.journal,
            NoticeRecord(self.record_file),
            self.lock_file,
            AGY,
            latest=self.ask_latest,
            version=self.ask_disk,
            build=self.ask_build,
            auto_update=lambda: True,
        )
        other_session._look(RUNNING)
        self.assertEqual(len(self.notifications), 1)

    def test_a_newer_version_is_announced_again(self) -> None:
        notifier = self.notifier()
        notifier._look(RUNNING)
        self.latest, self.disks = NEWEST, [NEWEST]
        notifier._look(RUNNING)
        first, second = self.notifications
        self.assertIn(str(NEWER), first)
        self.assertIn(str(NEWEST), second)

    def test_a_version_older_than_the_one_announced_is_not_announced(self) -> None:
        self.record.save(NEWEST)
        self.notifier()._look(RUNNING)
        self.assertEqual(self.notifications, [])

    def test_a_notice_is_remembered_before_it_is_shown(self) -> None:
        remembered_at_alert: list[bool] = []

        def alert(message: str, detail: str = "") -> None:
            remembered_at_alert.append(self.record.told(NEWER))

        with mock.patch.object(self.journal, "alert", side_effect=alert):
            self.notifier()._look(RUNNING)
        self.assertEqual(remembered_at_alert, [True])

    def test_a_notice_that_cannot_be_remembered_is_not_shown(self) -> None:
        with (
            mock.patch.object(self.record, "save", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            self.notifier()._look(RUNNING)
        self.assertEqual(self.notifications, [])

    def test_a_record_that_is_unreadable_counts_as_nothing_told(self) -> None:
        self.record_file.parent.mkdir(parents=True)
        for text in ("{half of a wri", "[]", '{"announced": "soon"}', '{"announced": 126}', "{}"):
            with self.subTest(text=text):
                self.notifications.clear()
                self.record_file.write_text(text, encoding="utf-8")
                self.notifier()._look(RUNNING)
                self.assertEqual(len(self.notifications), 1)
                self.assertTrue(self.record.told(NEWER))


class SessionsTest(NoticeTest):
    def setUp(self) -> None:
        super().setUp()
        self.disks = [NEWER]

    def test_a_session_that_finds_another_one_at_work_leaves_it_to_that_one(self) -> None:
        notifier = self.notifier()
        with try_exclusive(self.lock_file) as holder:
            self.assertTrue(holder)
            notifier._look(RUNNING)
        self.assertEqual((self.notifications, self.disk_asked), ([], 0))
        self.assertFalse(self.record_file.exists())
        # Left alone, the next look is the one that announces.
        notifier._look(RUNNING)
        self.assertEqual(len(self.notifications), 1)

    def test_what_another_session_announced_while_this_one_waited_is_not_repeated(self) -> None:
        with mock.patch.object(self.record, "told", side_effect=[False, True]):
            self.notifier()._look(RUNNING)
        self.assertEqual((self.notifications, self.disk_asked), ([], 0))

    def test_the_lock_is_free_again_after_a_look(self) -> None:
        self.notifier()._look(RUNNING)
        with try_exclusive(self.lock_file) as alone:
            self.assertTrue(alone)

    def test_the_lock_is_free_again_after_a_look_that_failed(self) -> None:
        with (
            mock.patch.object(self.record, "save", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            self.notifier()._look(RUNNING)
        with try_exclusive(self.lock_file) as alone:
            self.assertTrue(alone)


if __name__ == "__main__":
    unittest.main()
