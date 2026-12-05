"""The background check of an agy build: silent unless it fails, repeated until it passes."""

from __future__ import annotations

import threading
import time
import unittest
from functools import partial
from unittest import mock

from agylib import build_verifier
from agylib._platform import DefaultFileLock
from agylib.build_record import Build, BuildRecord
from agylib.build_verifier import BuildVerifier, verify_in_background
from agylib.journal import Journal
from agylib.selftest import Check, Report
from tests.tmpdir import TempDirTestCase

BUILD = Build(10, 20)
NEWER = Build(10, 21)
PASSING = Report([Check("钩子送达 Stop 事件", True)], BUILD)
FAILING = Report(
    [Check("钩子送达 Stop 事件", False, "没有收到任何事件"), Check("事件带会话 ID", True)], BUILD
)
UNDECIDED = Report([Check("已登录 agy", False)])
WAIT_SECONDS = 10


class VerifierTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.record = BuildRecord(self.tmp / "state" / "build-record.json")
        self.lock_file = self.tmp / "state" / "build-record.lock"
        self.journal_file = self.tmp / "journal.log"
        self.notifications: list[str] = []
        self.journal = Journal(self.journal_file, self.notifications.append)
        # What the stand-in checker answers, one report per check.
        self.reports: list[Report] = []
        self.checked = 0
        pause = mock.patch.object(build_verifier, "_RETRY_PAUSE_SECONDS", 0.0)
        pause.start()
        self.addCleanup(pause.stop)
        crashes = mock.patch("threading.excepthook")
        self.crashes = crashes.start()
        self.addCleanup(crashes.stop)

    def check(self, _cancel: threading.Event) -> Report:
        self.checked += 1
        return self.reports.pop(0)

    def verifier(
        self,
        installed: Build | None = BUILD,
        record: BuildRecord | None = None,
        checker: build_verifier.Checker | None = None,
    ) -> BuildVerifier:
        return BuildVerifier(
            self.journal,
            record or self.record,
            self.lock_file,
            installed=lambda: installed,
            checker=checker or self.check,
        )

    def run_to_end(self, verifier: BuildVerifier) -> None:
        verifier.start()
        self.join(verifier)

    def join(self, verifier: BuildVerifier) -> None:
        thread = verifier._thread
        assert thread is not None
        thread.join(WAIT_SECONDS)
        self.assertFalse(thread.is_alive())
        self.crashes.assert_not_called()

    def journaled(self) -> str:
        return self.journal_file.read_text(encoding="utf-8") if self.journal_file.exists() else ""


class JudgingTest(VerifierTest):
    def test_a_build_that_passes_is_recorded_without_a_word_to_the_user(self) -> None:
        self.reports = [PASSING]
        self.run_to_end(self.verifier())
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (1, "passed"))
        self.assertEqual(self.notifications, [])
        self.assertIn("通过", self.journaled())

    def test_a_build_that_fails_twice_is_recorded_and_reported_once(self) -> None:
        self.reports = [FAILING, FAILING]
        self.run_to_end(self.verifier())
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (2, "failed"))
        (message,) = self.notifications
        self.assertIn("自动切换", message)
        # What the user reads carries no check names and no agy output; the journal has them.
        for technical in ("Stop", "事件", "没有收到"):
            self.assertNotIn(technical, message)
        journaled = self.journaled()
        self.assertIn("钩子送达 Stop 事件（没有收到任何事件）", journaled)
        self.assertNotIn("事件带会话 ID", journaled)

    def test_a_failure_that_does_not_come_back_on_the_retry_is_not_reported(self) -> None:
        self.reports = [FAILING, PASSING]
        self.run_to_end(self.verifier())
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (2, "passed"))
        self.assertEqual(self.notifications, [])
        self.assertIn("稍后重试", self.journaled())

    def test_a_run_that_could_not_judge_is_neither_recorded_nor_reported(self) -> None:
        self.reports = [UNDECIDED]
        self.run_to_end(self.verifier())
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (1, None))
        self.assertEqual(self.notifications, [])
        # Only the journal hears of it, so the reason can be found when the check never settles.
        self.assertIn("没有结论：已登录 agy", self.journaled())

    def test_a_retry_that_could_not_judge_leaves_the_build_unjudged(self) -> None:
        self.reports = [FAILING, UNDECIDED]
        self.run_to_end(self.verifier())
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (2, None))
        self.assertEqual(self.notifications, [])
        self.assertIn("没有结论", self.journaled())
        self.assertNotIn("出错", self.journaled())

    def test_the_check_thread_never_keeps_the_process_alive(self) -> None:
        self.reports = [PASSING]
        verifier = self.verifier()
        self.run_to_end(verifier)
        assert verifier._thread is not None
        self.assertTrue(verifier._thread.daemon)

    def test_a_broken_checker_never_reaches_the_session(self) -> None:
        def broken(_cancel: threading.Event) -> Report:
            raise RuntimeError("boom")

        self.run_to_end(self.verifier(checker=broken))
        self.assertIn("boom", self.journaled())
        self.assertEqual((self.notifications, self.record.result_of(BUILD)), ([], None))

    def test_a_verdict_that_cannot_be_kept_is_journaled_and_not_reported(self) -> None:
        # Saving comes first: a failure that cannot be remembered would be reported at every start.
        self.reports = [FAILING, FAILING]
        with mock.patch.object(self.record, "save", side_effect=OSError("disk full")):
            self.run_to_end(self.verifier())
        self.assertIn("disk full", self.journaled())
        self.assertEqual(self.notifications, [])


class KnownBuildsTest(VerifierTest):
    def test_a_build_that_passed_is_not_checked_again(self) -> None:
        self.record.save(BUILD, "passed")
        self.run_to_end(self.verifier())
        self.assertEqual(self.checked, 0)
        self.assertFalse(self.lock_file.exists())

    def test_a_failed_build_is_looked_at_again_without_repeating_the_report(self) -> None:
        self.record.save(BUILD, "failed")
        self.reports = [FAILING]
        self.run_to_end(self.verifier())
        # One look, no retry pause: asking again cannot make a failure worth reporting twice.
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (1, "failed"))
        self.assertEqual(self.notifications, [])
        self.assertIn("仍未通过：钩子送达 Stop 事件（没有收到任何事件）", self.journaled())

    def test_a_failed_build_that_works_again_is_recorded_and_left_alone(self) -> None:
        self.record.save(BUILD, "failed")
        self.reports = [PASSING]
        self.run_to_end(self.verifier())
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (1, "passed"))
        self.assertEqual(self.notifications, [])
        self.assertIn("已恢复通过", self.journaled())
        self.run_to_end(self.verifier())
        self.assertEqual(self.checked, 1)

    def test_a_failure_is_reported_at_the_first_start_only(self) -> None:
        self.reports = [FAILING, FAILING, FAILING, FAILING]
        for _start in range(3):
            self.run_to_end(self.verifier())
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (4, "failed"))
        self.assertEqual(len(self.notifications), 1)

    def test_a_failed_build_that_could_not_be_judged_stays_reported(self) -> None:
        self.record.save(BUILD, "failed")
        self.reports = [UNDECIDED]
        self.run_to_end(self.verifier())
        self.assertEqual(self.record.result_of(BUILD), "failed")
        self.assertEqual(self.notifications, [])

    def test_an_update_gets_its_own_check(self) -> None:
        self.record.save(BUILD, "failed")
        self.reports = [PASSING]
        self.run_to_end(self.verifier(installed=NEWER))
        self.assertEqual(self.checked, 1)

    def test_there_is_nothing_to_check_without_agy(self) -> None:
        self.run_to_end(self.verifier(installed=None))
        self.assertEqual(self.checked, 0)

    def test_a_build_judged_while_this_session_waited_for_the_lock_is_left_alone(self) -> None:
        record = mock.Mock(spec=BuildRecord)
        record.result_of.side_effect = [None, "passed"]
        self.run_to_end(self.verifier(record=record))
        self.assertEqual(self.checked, 0)
        record.save.assert_not_called()


class SharedLockTest(VerifierTest):
    def test_a_session_stands_aside_for_another_one_already_checking(self) -> None:
        self.lock_file.parent.mkdir(parents=True)
        lock = DefaultFileLock()
        with self.lock_file.open("a") as other_session:
            self.assertTrue(lock.try_lock(other_session, exclusive=True))
            self.run_to_end(self.verifier())
            lock.unlock(other_session)
        self.assertEqual(self.checked, 0)

    def test_sessions_starting_together_check_the_build_once(self) -> None:
        started, release = threading.Event(), threading.Event()

        def slow(_cancel: threading.Event) -> Report:
            started.set()
            release.wait(WAIT_SECONDS)
            return PASSING

        first = self.verifier(checker=slow)
        first.start()
        self.assertTrue(started.wait(WAIT_SECONDS))
        self.run_to_end(self.verifier())
        release.set()
        self.join(first)
        self.assertEqual((self.checked, self.record.result_of(BUILD)), (0, "passed"))

    def test_the_lock_is_free_again_once_the_check_is_done(self) -> None:
        self.reports = [UNDECIDED, UNDECIDED]
        self.run_to_end(self.verifier())
        self.run_to_end(self.verifier())
        self.assertEqual(self.checked, 2)


class SessionEndTest(VerifierTest):
    def test_a_check_cut_short_by_the_end_of_the_session_leaves_the_build_unjudged(self) -> None:
        started = threading.Event()

        def until_cancelled(cancel: threading.Event) -> Report:
            started.set()
            cancel.wait(WAIT_SECONDS)
            return Report([Check("自检被取消", False)])

        verifier = self.verifier(checker=until_cancelled)
        verifier.start()
        self.assertTrue(started.wait(WAIT_SECONDS))
        began = time.monotonic()
        verifier.finish()
        # Well inside the time `finish` is willing to wait: the check was told to stop.
        self.assertLess(time.monotonic() - began, build_verifier._JOIN_SECONDS / 2)
        self.join(verifier)
        self.assertEqual((self.record.result_of(BUILD), self.notifications), (None, []))
        # A check the session cut short is no news.
        self.assertEqual(self.journaled(), "")

    def test_the_end_of_the_session_during_the_pause_before_a_retry_abandons_it(self) -> None:
        first_check_done = threading.Event()

        def fails_once(_cancel: threading.Event) -> Report:
            self.checked += 1
            first_check_done.set()
            return FAILING

        with mock.patch.object(build_verifier, "_RETRY_PAUSE_SECONDS", 30.0):
            verifier = self.verifier(checker=fails_once)
            verifier.start()
            self.assertTrue(first_check_done.wait(WAIT_SECONDS))
            verifier.finish()
            self.join(verifier)
        self.assertEqual(self.checked, 1)
        self.assertEqual((self.record.result_of(BUILD), self.notifications), (None, []))

    def test_finishing_a_session_that_never_started_a_check_is_harmless(self) -> None:
        self.verifier().finish()


class VerifyInBackgroundTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.journal = Journal(self.tmp / "journal.log", lambda _message: None)
        self.record_file = self.tmp / "state" / "build-record.json"

    def test_without_a_record_file_nothing_is_checked(self) -> None:
        ran: list[str] = []
        with (
            mock.patch.object(build_verifier, "BuildVerifier") as verifier_class,
            verify_in_background(self.journal, None),
        ):
            ran.append("block")
        self.assertEqual(ran, ["block"])
        verifier_class.assert_not_called()

    def test_the_check_runs_beside_the_block_and_ends_with_it(self) -> None:
        events: list[str] = []
        verifier = mock.Mock()
        verifier.start.side_effect = lambda: events.append("start")
        verifier.finish.side_effect = lambda: events.append("finish")
        with (
            mock.patch.object(build_verifier, "BuildVerifier", return_value=verifier) as cls,
            verify_in_background(self.journal, self.record_file),
        ):
            events.append("block")
        self.assertEqual(events, ["start", "block", "finish"])
        journal, record, lock_file = cls.call_args.args
        self.assertIs(journal, self.journal)
        self.assertIsInstance(record, BuildRecord)
        self.assertEqual(lock_file, self.record_file.with_suffix(".lock"))

    def test_the_check_ends_even_when_the_block_fails(self) -> None:
        verifier = mock.Mock()
        with (
            mock.patch.object(build_verifier, "BuildVerifier", return_value=verifier),
            self.assertRaises(RuntimeError),
            verify_in_background(self.journal, self.record_file),
        ):
            raise RuntimeError("the session broke")
        verifier.finish.assert_called_once_with()

    def test_a_new_build_is_judged_and_remembered_through_the_real_record(self) -> None:
        checker = mock.Mock(return_value=PASSING)
        real = partial(BuildVerifier, installed=lambda: BUILD, checker=checker)
        with (
            mock.patch.object(build_verifier, "BuildVerifier", real),
            verify_in_background(self.journal, self.record_file),
        ):
            pass
        self.assertEqual(BuildRecord(self.record_file).result_of(BUILD), "passed")
        checker.assert_called_once()
        self.assertTrue(self.record_file.with_suffix(".lock").exists())


if __name__ == "__main__":
    unittest.main()
