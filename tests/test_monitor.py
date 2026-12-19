"""The session monitor's list: which sessions it lists, supervised or not, and in what order."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from collections.abc import Callable, Sequence
from unittest import mock

from agylib import monitor
from agylib.errors import UserFacingError
from agylib.hud import Activity
from tests.monitor_env import (
    POSIX_ONLY,
    SUPERVISOR,
    LiveFolderTestCase,
    ps_rows,
)
from tests.tmpdir import TempDirTestCase


class CollectTest(LiveFolderTestCase):
    def _activities(self, alive: Callable[[Sequence[int]], set[int]]) -> list[Activity | None]:
        return [status.activity for status in monitor.collect(self.tmp, alive)]

    def test_only_the_sessions_still_supervised_are_listed(self) -> None:
        self.live(11, "working")
        self.live(12, "idle")
        asked: list[Sequence[int]] = []

        def alive(pids: Sequence[int]) -> set[int]:
            asked.append(pids)
            return {11}

        self.assertEqual(self._activities(alive), [Activity.WORKING])
        self.assertEqual(asked, [[11, 12]])

    def test_what_wants_the_user_comes_first_then_what_works_then_what_waits(self) -> None:
        for pid, name in enumerate(
            ("idle", "starting", "working", "confirm", "review", "subagent_idle", "question"), 1
        ):
            self.live(pid, name)
        self.live(8, "idle", agent_state="error")
        self.assertEqual(
            self._activities(lambda pids: set(pids)),
            [
                *(Activity.CONFIRM, Activity.REVIEW, Activity.INPUT, Activity.ERROR),
                *(Activity.WORKING, Activity.SUBAGENT, Activity.STARTING, Activity.IDLE),
            ],
        )

    def test_a_status_that_says_nothing_of_the_activity_comes_last(self) -> None:
        (self.tmp / "1.json").write_text("{}", encoding="utf-8")
        self.live(2, "idle")
        self.assertEqual(self._activities(lambda pids: set(pids)), [Activity.IDLE, None])

    def test_files_that_are_no_session_are_left_alone(self) -> None:
        (self.tmp / "notes.json").write_text("{}", encoding="utf-8")
        (self.tmp / "12.json.345").write_text("{}", encoding="utf-8")  # half published
        (self.tmp / "12.txt").write_text("{}", encoding="utf-8")
        asked: list[Sequence[int]] = []

        def alive(pids: Sequence[int]) -> set[int]:
            asked.append(pids)
            return set()

        monitor.collect(self.tmp, alive)
        self.assertEqual(asked, [[]])

    def test_what_is_no_status_is_skipped(self) -> None:
        (self.tmp / "1.json").write_text("not json", encoding="utf-8")
        (self.tmp / "2.json").write_text("[1]", encoding="utf-8")
        (self.tmp / "3.json").mkdir()
        self.live(4, "idle")
        self.assertEqual(self._activities(lambda pids: set(pids)), [Activity.IDLE])

    def test_a_session_that_ends_while_the_folder_is_read_is_skipped(self) -> None:
        self.live(1, "working")
        self.live(2, "idle")

        def alive(pids: Sequence[int]) -> set[int]:
            (self.tmp / "1.json").unlink()
            return set(pids)

        self.assertEqual(self._activities(alive), [Activity.IDLE])

    def test_a_supervisor_without_a_file_is_ignored(self) -> None:
        self.live(11, "working")
        self.assertEqual(self._activities(lambda pids: {11, 999}), [Activity.WORKING])

    def test_without_sessions_no_process_is_listed(self) -> None:
        with mock.patch("agylib.monitor.subprocess.run", side_effect=AssertionError("no ps")):
            self.assertEqual(monitor.collect(self.tmp / "missing"), [])
            self.assertEqual(monitor.collect(self.tmp), [])


class SupervisedTest(TempDirTestCase):
    def test_an_agy_auto_and_the_app_core_are_supervisors(self) -> None:
        with ps_rows(
            f"11 1 ttys001 {SUPERVISOR} --flag",
            "12 1 ttys002 -zsh",
            "13 1 ?? /Applications/agy.app/Contents/Resources/core/bin/agy-core launch --a b",
        ) as run:
            self.assertEqual(monitor.supervised([11, 12, 13]), {11, 13})
        self.assertEqual(run.call_args.args[0][-2:], ["-p", "11,12,13"])

    def test_no_process_asks_nothing(self) -> None:
        with mock.patch("agylib.monitor.subprocess.run", side_effect=AssertionError("no ps")):
            self.assertEqual(monitor.supervised([]), set())

    def test_a_ps_that_cannot_run_is_reported_in_words(self) -> None:
        for failure in (FileNotFoundError("ps"), subprocess.TimeoutExpired("ps", 10)):
            with (
                self.subTest(failure=type(failure).__name__),
                mock.patch("agylib.monitor.subprocess.run", side_effect=failure),
                self.assertRaises(UserFacingError) as caught,
            ):
                monitor.supervised([1])
            self.assertEqual(str(caught.exception), "没能列出正在运行的会话，请稍后再试")

    @POSIX_ONLY
    def test_the_real_ps_tells_a_supervisor_from_another_process_and_from_one_that_ended(
        self,
    ) -> None:
        child = self._start("agy-auto")
        self.assertEqual(monitor.supervised([child.pid, os.getpid()]), {child.pid})
        child.kill()
        child.wait()
        self.assertEqual(monitor.supervised([child.pid]), set())

    @POSIX_ONLY
    def test_a_roster_follows_real_processes(self) -> None:
        supervisor, other = self._start("agy-auto"), self._start("tool")
        roster = monitor.Roster()
        self.assertEqual(roster([supervisor.pid, other.pid]), {supervisor.pid})
        supervisor.kill()
        supervisor.wait()
        self.assertEqual(roster([supervisor.pid, other.pid]), set())

    def _start(self, name: str) -> subprocess.Popen[bytes]:
        """A process that sleeps, as the script `name` run by the interpreter."""
        script = self.tmp / name
        script.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
        process = subprocess.Popen([sys.executable, str(script)])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process


class RosterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.running = {1, 2, 3}
        self.supervisors = {1, 3}
        self.asked: list[list[int]] = []

        def supervised(pids: Sequence[int]) -> set[int]:
            self.asked.append(list(pids))
            return self.supervisors & set(pids)

        for name, replacement in (
            ("_running", lambda pid: pid in self.running),
            ("supervised", supervised),
        ):
            patcher = mock.patch(f"agylib.monitor.{name}", replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.roster = monitor.Roster()

    def _asks(self) -> list[list[int]]:
        return [pids for pids in self.asked if pids]

    def test_it_names_the_supervisors_among_the_pids_that_run(self) -> None:
        self.assertEqual(self.roster([1, 2, 3, 4]), {1, 3})
        self.assertEqual(self._asks(), [[1, 2, 3]])

    def test_a_pid_is_asked_about_once_supervisor_or_not(self) -> None:
        for _ in range(3):
            self.assertEqual(self.roster([1, 2]), {1})
        self.assertEqual(self._asks(), [[1, 2]])

    def test_a_pid_that_ended_is_forgotten_so_whoever_takes_its_number_is_asked(self) -> None:
        self.assertEqual(self.roster([1]), {1})
        self.running.discard(1)
        self.assertEqual(self.roster([1]), set())
        self.running.add(1)  # another process took the number
        self.supervisors.discard(1)
        self.assertEqual(self.roster([1]), set())
        self.assertEqual(self._asks(), [[1], [1]])


if __name__ == "__main__":
    unittest.main()
