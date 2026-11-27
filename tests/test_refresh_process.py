"""A refresh terminated mid-probe leaves the live CLI slot and slot lock untouched."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from agylib.accounts import AccountStore
from tests.support import FileKeychain, kill_quietly

REPO_ROOT = Path(__file__).resolve().parent.parent
LIVE = "b@x.com"
ACCOUNTS = ["a@x.com", LIVE, "c@x.com"]


class TerminationTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.keychain = FileKeychain(self.tmp / "keychain.json")
        self.keychain.seed(ACCOUNTS, live=LIVE)
        self.store = AccountStore(self.keychain, self.tmp / "slot.lock")

    def _start_child(self) -> subprocess.Popen[bytes]:
        child = subprocess.Popen(
            [sys.executable, "-m", "tests.refresh_child", str(self.tmp)], cwd=REPO_ROOT
        )
        self.addCleanup(kill_quietly, child.pid)
        return child

    def _wait_until_probing(self, child: subprocess.Popen[bytes], marker: Path) -> None:
        deadline = time.monotonic() + 30
        while not marker.exists():
            self.assertIsNone(child.poll(), "the refresh ended before probing")
            self.assertLess(time.monotonic(), deadline, "the probe never started")
            time.sleep(0.05)

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGTERM/SIGHUP signal delivery")
    def test_termination_never_mutates_slot_or_blocks_lock(self) -> None:
        from agylib import _platform

        for sig in _platform.termination_signals():
            with self.subTest(signal=sig.name):
                before = self.store.slot_raw()
                child = self._start_child()
                self._wait_until_probing(child, self.tmp / "probing")
                # Even while refresh is stuck mid-probe, the live slot and slot lock are free.
                self.assertEqual(self.store.slot_raw(), before)
                with self.store.locked(timeout=0.5):
                    pass
                child.send_signal(sig)
                self.assertEqual(child.wait(timeout=15), 128 + sig)
                self.assertEqual(self.store.slot_raw(), before)
                (self.tmp / "probing").unlink()


if __name__ == "__main__":
    unittest.main()
