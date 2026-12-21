"""A process started to outlast its caller runs on its own, and its caller does not wait for it."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

from agylib import _platform
from tests.tmpdir import TempDirTestCase

WAIT_SECONDS = 30.0


class SpawnDetachedTest(TempDirTestCase):
    def wait_for(self, path: Path) -> str:
        deadline = time.monotonic() + WAIT_SECONDS
        while not path.exists():
            self.assertLess(time.monotonic(), deadline, f"{path.name} never appeared")
            time.sleep(0.02)
        return path.read_text(encoding="utf-8")

    def test_the_program_goes_on_by_itself_while_the_caller_has_long_moved_on(self) -> None:
        marker = self.tmp / "done"
        program = f"import time; time.sleep(1); open({str(marker)!r}, 'w').write('done')"
        _platform.spawn_detached([sys.executable, "-c", program])
        self.assertFalse(marker.exists())
        self.assertEqual(self.wait_for(marker), "done")

    @unittest.skipIf(sys.platform == "win32", "sessions are a POSIX notion")
    def test_it_is_the_leader_of_a_session_of_its_own_so_the_caller_ending_cannot_stop_it(
        self,
    ) -> None:
        marker = self.tmp / "ids"
        program = (
            f"import os; open({str(marker)!r}, 'w').write(f'{{os.getsid(0)}} {{os.getpid()}}')"
        )
        _platform.spawn_detached([sys.executable, "-c", program])
        session, own = self.wait_for(marker).split()
        self.assertEqual(session, own)

    def test_a_program_that_does_not_exist_raises_for_the_caller_to_decide(self) -> None:
        with self.assertRaises(OSError):
            _platform.spawn_detached([str(self.tmp / "no-such-program")])
