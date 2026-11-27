"""Process-tree snapshot and reaping, against real processes."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from collections.abc import Callable
from unittest import mock

from agylib import proctree
from tests.support import kill_quietly

IDLE = [sys.executable, "-c", "import time; time.sleep(1000)"]
STUBBORN = [
    sys.executable,
    "-c",
    "import signal, time\n"
    "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
    "print('ready', flush=True)\n"
    "time.sleep(1000)",
]


def wait_until(condition: Callable[[], bool], seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


class ProcessTestCase(unittest.TestCase):
    def spawn(
        self,
        command: list[str],
        *,
        start_new_session: bool = False,
    ) -> subprocess.Popen[str]:
        creationflags = 0
        posix_new_session = False
        if start_new_session and sys.platform == "win32":
            detached_flag = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            new_group_flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            creationflags = detached_flag | new_group_flag
        elif start_new_session:
            posix_new_session = True
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            text=True,
            start_new_session=posix_new_session,
            creationflags=creationflags,
        )
        self.addCleanup(self._discard, proc)
        return proc

    @staticmethod
    def _discard(proc: subprocess.Popen[str]) -> None:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        if proc.stdout:
            proc.stdout.close()


class DescendantsTest(ProcessTestCase):
    def test_lists_grandchildren_before_their_parents(self) -> None:
        if sys.platform == "win32":
            cmd = [
                sys.executable,
                "-c",
                "import subprocess, sys, time; "
                "p1 = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(100)']); "
                "p2 = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(100)']); "
                "time.sleep(100)",
            ]
        else:
            cmd = ["sh", "-c", "sleep 1000 & sleep 1000 & wait"]
        shell = self.spawn(cmd)
        self.assertTrue(wait_until(lambda: len(proctree.descendants(shell.pid)) == 2))
        sleepers = proctree.descendants(shell.pid)
        for sleeper in sleepers:
            self.addCleanup(kill_quietly, sleeper)
        everything = proctree.descendants(os.getpid())
        for sleeper in sleepers:
            self.assertLess(everything.index(sleeper), everything.index(shell.pid))

    def test_unrelated_processes_are_not_included(self) -> None:
        parent, other = self.spawn(IDLE), self.spawn(IDLE)
        self.assertNotIn(other.pid, proctree.descendants(parent.pid))
        self.assertEqual(proctree.descendants(parent.pid), [])

    @unittest.skipIf(sys.platform == "win32", "POSIX ps helper missing case")
    def test_a_missing_ps_means_no_descendants(self) -> None:
        with mock.patch(
            "agylib._platform.darwin.subprocess.run", side_effect=FileNotFoundError("ps")
        ):
            self.assertEqual(proctree.descendants(os.getpid()), [])

    def test_detached_children_ignores_same_pgid_and_tracks_live_sessions(self) -> None:
        same_group = self.spawn(IDLE)
        detached = self.spawn(IDLE, start_new_session=True)

        found = proctree.detached_children(os.getpid())
        self.assertIn(detached.pid, found)
        self.assertNotIn(same_group.pid, found)
        self.assertEqual(proctree.live_pids([detached.pid, 2**30]), {detached.pid})

        detached.terminate()
        detached.wait()
        self.assertNotIn(detached.pid, proctree.detached_children(os.getpid()))
        self.assertEqual(proctree.live_pids([detached.pid]), set())


class ReapTest(ProcessTestCase):
    def reaped_in_background(self, proc: subprocess.Popen[str]) -> threading.Thread:
        """Collect the exit status as soon as it comes, as init would for an orphan."""
        thread = threading.Thread(target=proc.wait, daemon=True)
        thread.start()
        return thread

    def test_polite_processes_get_sigterm_and_no_escalation(self) -> None:
        proc = self.spawn(IDLE)
        waiter = self.reaped_in_background(proc)
        started = time.monotonic()
        proctree.reap([proc.pid], grace_seconds=5)
        waiter.join(5)
        if sys.platform == "win32":
            self.assertIsNotNone(proc.returncode)
        else:
            self.assertEqual(proc.returncode, -signal.SIGTERM)
        self.assertLess(time.monotonic() - started, 2)

    @unittest.skipIf(sys.platform == "win32", "POSIX SIG_IGN / SIGKILL semantics")
    def test_processes_ignoring_sigterm_are_killed_after_the_grace_period(self) -> None:
        if sys.platform == "win32":
            return
        proc = self.spawn(STUBBORN)
        assert proc.stdout is not None
        self.assertEqual(proc.stdout.readline().strip(), "ready")
        waiter = self.reaped_in_background(proc)
        proctree.reap([proc.pid], grace_seconds=0.3)
        waiter.join(5)
        self.assertEqual(proc.returncode, -signal.SIGKILL)

    def test_pids_that_are_already_gone_are_ignored(self) -> None:
        cmd = [sys.executable, "-c", "pass"] if sys.platform == "win32" else ["true"]
        proc = self.spawn(cmd)
        proc.wait()
        proctree.reap([proc.pid, 2**30], grace_seconds=0.1)


if __name__ == "__main__":
    unittest.main()
