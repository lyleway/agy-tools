"""A refresh that is terminated mid-probe must leave the keychain slot as it found it."""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from agylib.accounts import SLOT_ACCOUNT, SLOT_SERVICE, AccountStore, email_of
from tests.support import FileKeychain, kill_quietly, survivors

REPO_ROOT = Path(__file__).resolve().parent.parent
LIVE = "b@x.com"
FIRST_PROBED = "a@x.com"
ACCOUNTS = [FIRST_PROBED, LIVE, "c@x.com"]


class TerminationTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.keychain = FileKeychain(self.tmp / "keychain.json")
        self.keychain.seed(ACCOUNTS, live=LIVE)

    def _slot_email(self) -> str:
        raw = self.keychain.read(SLOT_SERVICE, SLOT_ACCOUNT)
        assert raw is not None
        return email_of(raw)

    def _start_child(self, mode: str) -> subprocess.Popen[bytes]:
        child = subprocess.Popen(
            [sys.executable, "-m", "tests.refresh_child", str(self.tmp), mode], cwd=REPO_ROOT
        )
        self.addCleanup(kill_quietly, child.pid)
        return child

    def _wait_until_probing(self, child: subprocess.Popen[bytes], marker: Path) -> None:
        deadline = time.monotonic() + 30
        while not marker.exists():
            self.assertIsNone(child.poll(), "the refresh ended before probing")
            self.assertLess(time.monotonic(), deadline, "the probe never started")
            time.sleep(0.05)

    def _terminate_during_probe(self, mode: str, marker: str, sig: signal.Signals) -> None:
        child = self._start_child(mode)
        self._wait_until_probing(child, self.tmp / marker)
        # The probe has put another account's login into the slot: that is what must not stay.
        self.assertEqual(self._slot_email(), FIRST_PROBED)

        child.send_signal(sig)

        self.assertEqual(child.wait(timeout=15), 128 + sig)
        self.assertEqual(self._slot_email(), LIVE)
        with AccountStore(self.keychain, self.tmp / "slot.lock").locked(timeout=1):
            pass  # the lock is free again

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGTERM/SIGHUP signal delivery")
    def test_sigterm_and_sighup_restore_the_slot(self) -> None:
        from agylib import _platform

        for sig in _platform.termination_signals():
            with self.subTest(signal=sig.name):
                self._terminate_during_probe("fake-query", "probing", sig)
                self.keychain.seed(ACCOUNTS, live=LIVE)
                (self.tmp / "probing").unlink()

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGTERM signal delivery")
    def test_termination_also_kills_the_agy_it_was_waiting_for(self) -> None:
        self._terminate_during_probe("fake-agy", "record.json", signal.SIGTERM)
        record = json.loads((self.tmp / "record.json").read_text(encoding="utf-8"))
        pids = [record["pid"], record["helper_pid"]]
        for pid in pids:
            self.addCleanup(kill_quietly, pid)
        self.assertEqual(survivors(pids), [])


if __name__ == "__main__":
    unittest.main()
