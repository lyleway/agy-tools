"""Supervisor process handling: locking, races, killing, relaunch failure, real signals."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Iterable
from pathlib import Path
from unittest import mock

from agylib import _platform, proctree
from agylib.accounts import AccountError, AccountStore
from agylib.paths import AGY_AUTO_BIN
from agylib.selection import Choice
from agylib.switcher import Switcher
from tests.scenario import CONVERSATION, Scenario, quota_event
from tests.support import TEST_SETTINGS, kill_quietly, process_exists, survivors, write_plan

REPO = Path(__file__).resolve().parent.parent


class RaceTest(unittest.TestCase):
    def test_user_quitting_while_accounts_are_probed_is_respected(self) -> None:
        s = Scenario(
            self,
            [{"events": [quota_event()], "exit_after": 0.3, "exit_code": 4}],
            [Choice("b@x.com", 90)],
            pick_delay=0.7,
        )
        before = s.slot_raw()
        self.assertEqual(s.run()[0], 4)
        self.assertEqual(len(s.launches()), 1)
        self.assertEqual(s.slot_raw(), before)

    def test_sigterm_while_probing_stops_without_relaunching(self) -> None:
        s = Scenario(self, [{"events": [quota_event()]}], [Choice("b@x.com", 90)], pick_delay=30.0)
        finished = threading.Event()
        self.addCleanup(finished.set)

        def stop_once_probing() -> None:
            # Keyed to the probe, not to a clock: agy has its SIGTERM handler in place by the
            # time its quota event is out, but a busy machine can take longer than any fixed
            # delay to get there, and a SIGTERM before that kills agy (143) instead of stopping it.
            while not s.pick_calls:
                if finished.wait(0.01):
                    return
            signal.raise_signal(signal.SIGTERM)

        threading.Thread(target=stop_once_probing, daemon=True).start()
        started = time.monotonic()
        self.assertEqual(s.run()[0], 0)
        self.assertLess(time.monotonic() - started, 10.0)
        self.assertEqual(len(s.launches()), 1)
        self.assertNotIn("额度", s.journal())

    def test_sigterm_while_the_account_is_being_activated_does_not_start_a_new_agy(self) -> None:
        s = Scenario(self, [{"events": [quota_event()]}, {}], [Choice("b@x.com", 90)])
        real_activate = AccountStore.activate

        def stopped_mid_switch(store: AccountStore, email: str) -> None:
            signal.raise_signal(signal.SIGTERM)
            real_activate(store, email)

        with mock.patch.object(AccountStore, "activate", stopped_mid_switch):
            self.assertEqual(s.run()[0], 0)
        self.assertEqual(len(s.launches()), 1)
        self.assertEqual(s.slot_email(), "b@x.com")

    def test_sigterm_just_before_the_new_agy_starts_still_stops_it(self) -> None:
        s = Scenario(self, [{"events": [quota_event()]}, {}], [Choice("b@x.com", 90)])
        real_announce = Switcher._announce

        def stopped_before_relaunch(switcher: Switcher, message: str) -> None:
            real_announce(switcher, message)
            signal.raise_signal(signal.SIGTERM)

        with mock.patch.object(Switcher, "_announce", stopped_before_relaunch):
            code, _ = s.run()
        # Stopped by the request (agy may not have set up its handler yet, hence 143), not
        # killed (137) after a grace period for never having been asked.
        self.assertIn(code, (0, 143))

    def test_slot_stays_locked_until_the_new_agy_has_read_its_login(self) -> None:
        settings = dataclasses.replace(TEST_SETTINGS, credential_grace_seconds=1.0)
        s = Scenario(
            self,
            [{"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice("b@x.com", 90)],
            settings=settings,
        )
        other = AccountStore(s.keychain, s.tmp / "slot.lock")
        results: list[bool] = []

        def contend() -> None:
            deadline = time.monotonic() + 8
            while len(s.launches()) < 2 and time.monotonic() < deadline:
                time.sleep(0.02)
            try:
                with other.locked(timeout=0.2):
                    results.append(True)
            except AccountError:
                results.append(False)

        thread = threading.Thread(target=contend)
        thread.start()
        s.run()
        thread.join(10)
        self.assertEqual(results, [False])
        with other.locked(timeout=1):
            pass

    def test_waits_for_a_busy_slot_before_starting_agy(self) -> None:
        s = Scenario(self, [{"exit_after": 0.1}])
        other = AccountStore(s.keychain, s.tmp / "slot.lock")
        acquired, released_at = threading.Event(), []

        def hold() -> None:
            with other.locked():
                acquired.set()
                time.sleep(0.6)
            released_at.append(time.time())

        thread = threading.Thread(target=hold)
        thread.start()
        acquired.wait(5)
        _, err = s.run()
        thread.join(5)
        started = s.launches()[0]["t"]
        assert isinstance(started, float)
        self.assertGreaterEqual(started, released_at[0] - 0.05)
        self.assertIn("正在等待", err)

    def test_the_settled_account_is_the_one_a_switch_under_way_ends_on(self) -> None:
        s = Scenario(self, [])
        other = AccountStore(s.keychain, s.tmp / "slot.lock")
        acquired = threading.Event()

        def switch() -> None:
            with other.locked():
                acquired.set()
                time.sleep(0.4)
                other.activate("b@x.com")

        thread = threading.Thread(target=switch)
        thread.start()
        acquired.wait(5)
        with contextlib.redirect_stderr(io.StringIO()):
            account = s.supervisor.settled_account()
        thread.join(5)
        self.assertEqual(account, "b@x.com")

    def test_a_slot_without_a_readable_login_has_no_settled_account(self) -> None:
        for raw in ("", "not-a-login"):
            with self.subTest(raw=raw):
                s = Scenario(self, [])
                (s.tmp / "antigravity-oauth-token").write_text(raw, encoding="utf-8")
                self.assertEqual(s.supervisor.settled_account(), "")


class ProcessTest(unittest.TestCase):
    def test_each_launch_gets_its_own_private_events_file_which_is_cleaned_up(self) -> None:
        s = Scenario(
            self, [{"events": [quota_event()]}, {"exit_after": 0.2}], [Choice("b@x.com", 90)]
        )
        s.run()
        first, second = s.launches()
        self.assertNotEqual(first["events_env"], second["events_env"])
        if sys.platform != "win32":
            self.assertEqual((first["events_mode"], second["events_mode"]), (0o600, 0o600))
        self.assertEqual(list((s.tmp / "events").iterdir()), [])
        if sys.platform != "win32":
            self.assertEqual((s.tmp / "events").stat().st_mode & 0o777, 0o700)

    def test_each_launch_is_told_where_agy_auto_is_for_the_hook_scripts_to_find(self) -> None:
        s = Scenario(
            self, [{"events": [quota_event()]}, {"exit_after": 0.2}], [Choice("b@x.com", 90)]
        )
        s.run()
        self.assertEqual(
            [launch["auto_bin_env"] for launch in s.launches()], [str(AGY_AUTO_BIN)] * 2
        )

    @unittest.skipIf(
        sys.platform == "win32", "Windows TerminateProcess cannot be ignored via SIGTERM"
    )
    def test_unresponsive_agy_is_killed_and_the_terminal_reset(self) -> None:
        settings = dataclasses.replace(TEST_SETTINGS, terminate_timeout_seconds=0.4)
        s = Scenario(
            self,
            [{"events": [quota_event()], "ignore_term": True}, {"exit_after": 0.2}],
            [Choice("b@x.com", 90)],
            settings=settings,
        )
        with mock.patch("agylib.agy_process.terminal.sane") as sane:
            self.assertEqual(s.run()[0], 0)
        sane.assert_called_once_with()
        first = s.launches()[0]["pid"]
        assert isinstance(first, int)
        self.assertFalse(process_exists(first))
        self.assertEqual(len(s.launches()), 2)

    def test_helpers_left_behind_by_a_stopped_agy_are_reaped(self) -> None:
        # A real agy stops the MCP servers it has connected to, but not ones still starting.
        launches: list[dict[str, object]] = [
            {"events": [quota_event()], "helpers": 2},
            {"exit_after": 0.2},
        ]
        s = Scenario(self, launches, [Choice("b@x.com", 90)])
        s.run()
        helpers = s.helper_pids(0)
        self.assertEqual(len(helpers), 2)
        for pid in helpers:
            self.addCleanup(kill_quietly, pid)
        self.assertEqual(survivors(helpers), [])

    def test_only_the_helpers_of_the_agy_being_stopped_are_reaped(self) -> None:
        # Pids of earlier launches may belong to unrelated processes by the time of a later
        # switch (a session can last days), so they must never be signalled again.
        launches: list[dict[str, object]] = [
            {"events": [quota_event()], "helpers": 1},
            {"events": [quota_event()], "helpers": 1},
            {"exit_after": 0.2},
        ]
        s = Scenario(self, launches, [Choice("b@x.com", 90), Choice("c@x.com", 90)])
        reaped: list[set[int]] = []
        real_reap = proctree.reap

        def recording_reap(pids: Iterable[int], grace_seconds: float) -> None:
            targets = list(pids)
            reaped.append(set(targets))
            real_reap(targets, grace_seconds)

        with mock.patch("agylib.agy_process.proctree.reap", recording_reap):
            s.run()
        self.assertEqual(reaped, [set(s.helper_pids(0)), set(s.helper_pids(1)), set()])

    def test_helpers_of_a_killed_agy_are_reaped_too(self) -> None:
        settings = dataclasses.replace(TEST_SETTINGS, terminate_timeout_seconds=0.4)
        launches: list[dict[str, object]] = [
            {"events": [quota_event()], "ignore_term": True, "helpers": 1},
            {"exit_after": 0.2},
        ]
        s = Scenario(self, launches, [Choice("b@x.com", 90)], settings=settings)
        with mock.patch("agylib.agy_process.terminal.sane"):
            s.run()
        helpers = s.helper_pids(0)
        for pid in helpers:
            self.addCleanup(kill_quietly, pid)
        self.assertEqual(survivors(helpers), [])

    def test_an_unexpected_error_never_leaves_agy_orphaned(self) -> None:
        s = Scenario(self, [{"events": [quota_event()]}], [RuntimeError("bug")])
        with self.assertRaises(RuntimeError):
            s.run()
        pid = int(str(s.launches()[0]["pid"]))
        self.addCleanup(kill_quietly, pid)  # only matters if the assertion below fails
        self.assertEqual(survivors([pid]), [])

    def test_failing_to_relaunch_says_how_to_resume_by_hand_with_the_new_account(self) -> None:
        launches: list[dict[str, object]] = [{"events": [quota_event()]}]
        s = Scenario(self, launches, [Choice("b@x.com", 90)], agy_wrapper=True)
        launches[0]["remove_wrapper"] = str(s.wrapper)
        write_plan(s.tmp, launches)
        code, err = s.run()
        self.assertEqual(code, 1)
        self.assertIn(f"agy --conversation={CONVERSATION}", err)
        self.assertEqual(s.slot_email(), "b@x.com")


class SignalTest(unittest.TestCase):
    """The supervisor in its own process, so real signals can be sent to it."""

    def _start(self, launches: list[dict[str, object]]) -> tuple[subprocess.Popen[str], Path]:
        tmp = Path(tempfile.mkdtemp(prefix="agy-sig-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        plan = write_plan(tmp, launches)
        proc = subprocess.Popen(
            [sys.executable, "-m", "tests.supervisor_harness", str(tmp)],
            cwd=REPO,
            env={**os.environ, "FAKE_AGY_PLAN": str(plan)},
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.addCleanup(proc.kill)
        record = tmp / "record.jsonl"
        deadline = time.monotonic() + 10
        while not record.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(record.exists(), "fake agy did not start")
        return proc, record

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGTERM signal delivery")
    def test_sigterm_reaches_agy_and_does_not_trigger_a_relaunch(self) -> None:
        proc, record = self._start([{}, {}])
        agy_pid = json.loads(record.read_text(encoding="utf-8").splitlines()[0])["pid"]
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(10), 0)
        self.assertEqual(len(record.read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual(_platform.live_pids([agy_pid]), set())

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGTERM signal delivery")
    def test_helpers_left_behind_by_an_agy_told_to_quit_are_reaped(self) -> None:
        proc, record = self._start([{"helpers": 1}])
        helpers = json.loads(record.read_text(encoding="utf-8").splitlines()[0])["helper_pids"]
        for pid in helpers:
            self.addCleanup(kill_quietly, pid)
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(10), 0)
        self.assertEqual(survivors(helpers), [])

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGTERM/SIGKILL escalation")
    def test_an_agy_killed_at_shutdown_takes_its_helpers_with_it(self) -> None:
        if sys.platform == "win32":
            return
        proc, record = self._start([{"ignore_term": True, "helpers": 1}])
        entry = json.loads(record.read_text(encoding="utf-8").splitlines()[0])
        helpers = [entry["pid"], *entry["helper_pids"]]
        for pid in helpers:
            self.addCleanup(kill_quietly, pid)
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(15), 128 + signal.SIGKILL)
        self.assertEqual(survivors(helpers), [])

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGINT console forwarding")
    def test_ctrl_c_does_not_take_the_supervisor_down(self) -> None:
        proc, _ = self._start([{}])
        proc.send_signal(signal.SIGINT)
        time.sleep(0.5)
        self.assertIsNone(proc.poll())
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(10), 0)


if __name__ == "__main__":
    unittest.main()
