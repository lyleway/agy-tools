"""Adding an account in an isolated temporary `--gemini_dir` without blocking live slots."""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import unittest
from collections.abc import Callable, Mapping
from unittest import mock

from agylib import probe
from agylib.accounts import (
    AccountStore,
    load_accounts,
    parse_login,
)
from agylib.add_account import (
    ATTEMPT_SECONDS,
    AccountAdder,
    AddAccountCancelledError,
    AddAccountError,
    Added,
)
from tests.support import ACCOUNTS, FAKE_AGY, FileKeychain, process_exists, write_plan
from tests.tmpdir import TempDirTestCase

A, B, _C = ACCOUNTS
NEW = "new@x.com"
Event = Mapping[str, object]


class AddAccountTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.keychain = FileKeychain(self.tmp / "keychain.json")
        self.keychain.seed([A, B], live=A)
        self.store = AccountStore(self.keychain, self.tmp / "slot.lock")
        self.accounts_file = self.tmp / "accounts.txt"
        self.accounts_file.write_text(f"{A}\n{B}\n", encoding="utf-8")
        self.events: list[Event] = []
        self.commands_in, self.commands_out = os.pipe()
        self.addCleanup(self._close_quietly, self.commands_in)
        self.addCleanup(self._close_quietly, self.commands_out)
        for patch in (
            mock.patch.object(probe, "QUOTA_GEMINI_DIR", self.tmp / "gemini"),
            mock.patch.object(probe, "REAL_GEMINI_DIR", self.tmp / "real-gemini"),
            mock.patch.object(probe, "PROBE_BIN_DIR", self.tmp / "bin"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.original = self.store.slot_raw()

    @staticmethod
    def _close_quietly(fd: int) -> None:
        with contextlib.suppress(OSError):
            os.close(fd)

    def send(self, **command: str) -> None:
        os.write(self.commands_out, json.dumps(command).encode() + b"\n")

    def run_adder(
        self,
        step: Mapping[str, object],
        on_event: Callable[[Event], None] | None = None,
        attempt_seconds: float = 15.0,
    ) -> Added:
        plan = write_plan(self.tmp, [dict(step)])

        def emit(event: Event) -> None:
            self.events.append(event)
            if on_event is not None:
                on_event(event)

        adder = AccountAdder(
            self.store,
            emit,
            self.commands_in,
            agy_bin=FAKE_AGY,
            accounts_file=self.accounts_file,
            attempt_seconds=attempt_seconds,
            lock_timeout=5.0,
        )
        with mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)}):
            return adder.run()

    def assert_slot_untouched(self) -> None:
        self.assertEqual(self.store.slot_raw(), self.original)

    def kinds(self) -> list[object]:
        return [event["event"] for event in self.events]

    def test_pasting_the_code_adds_the_account_and_leaves_live_slot_untouched(self) -> None:
        def on_event(event: Event) -> None:
            if event["event"] == "url":
                self.send(cmd="code", value="  GOOD-CODE  ")

        step = {"login_email": NEW, "login_code": "GOOD-CODE"}
        added = self.run_adder(step, on_event)
        self.assertEqual(added, Added(NEW, True, "consumer"))
        self.assertEqual(self.kinds(), ["url"])
        self.assertTrue(str(self.events[0]["url"]).startswith("https://accounts.google.com/"))
        expires_in = self.events[0]["expires_in"]
        assert isinstance(expires_in, int)
        self.assertTrue(0 < expires_in <= 30, expires_in)
        self.assertEqual(load_accounts(self.accounts_file), [A, B, NEW])
        backup = self.store.backup_raw(NEW)
        assert backup is not None
        self.assertEqual(parse_login(backup).email, NEW)
        self.assert_slot_untouched()

    def test_the_time_offered_is_what_agy_itself_waits_for_the_sign_in(self) -> None:
        def on_event(event: Event) -> None:
            if event["event"] == "url":
                self.send(cmd="code", value="GOOD-CODE")

        step = {"login_email": NEW, "login_code": "GOOD-CODE"}
        self.run_adder(step, on_event, attempt_seconds=ATTEMPT_SECONDS)
        self.assertEqual(self.events[0]["expires_in"], 60)

    def test_a_login_completed_in_the_browser_needs_no_code(self) -> None:
        added = self.run_adder({"login_email": NEW, "login_auto_after": 0.3})
        self.assertEqual(added.email, NEW)
        self.assert_slot_untouched()

    def test_signing_in_again_renews_the_stored_login(self) -> None:
        before = self.store.backup_raw(B)
        added = self.run_adder({"login_email": B, "login_auto_after": 0.2})
        self.assertEqual((added.email, added.is_new), (B, False))
        self.assertNotEqual(self.store.backup_raw(B), before)
        self.assertEqual(load_accounts(self.accounts_file), [A, B])
        self.assert_slot_untouched()

    def test_agy_rejecting_the_code_ends_the_attempt_with_the_slot_intact(self) -> None:
        def on_event(event: Event) -> None:
            if event["event"] == "url":
                self.send(cmd="code", value="WRONG")

        with self.assertRaisesRegex(AddAccountError, "没有完成"):
            self.run_adder({"login_email": NEW, "login_code": "GOOD"}, on_event)
        self.assertEqual(load_accounts(self.accounts_file), [A, B])
        self.assert_slot_untouched()

    def test_cancelling_stops_agy_and_keeps_the_slot(self) -> None:
        def on_event(event: Event) -> None:
            if event["event"] == "url":
                self.send(cmd="cancel")

        with self.assertRaises(AddAccountCancelledError):
            self.run_adder({"login_email": NEW, "login_code": "GOOD"}, on_event)
        self.assert_slot_untouched()
        pid = int(json.loads((self.tmp / "record.jsonl").read_text().splitlines()[0])["pid"])
        deadline = time.monotonic() + 5
        while process_exists(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(process_exists(pid))

    def test_the_app_going_away_counts_as_cancelling(self) -> None:
        os.close(self.commands_out)
        with self.assertRaises(AddAccountCancelledError):
            self.run_adder({"login_email": NEW, "login_code": "GOOD"})
        self.assert_slot_untouched()

    def test_no_login_in_time_ends_the_attempt(self) -> None:
        with self.assertRaisesRegex(AddAccountError, "超时"):
            self.run_adder({"login_email": NEW, "login_code": "GOOD"}, attempt_seconds=1.0)
        self.assert_slot_untouched()

    def test_adding_account_runs_without_clearing_or_locking_active_slot(self) -> None:
        other = AccountStore(self.keychain, self.tmp / "slot.lock")
        release = threading.Event()
        locked_ready = threading.Event()

        def hold_lock() -> None:
            with other.locked():
                locked_ready.set()
                release.wait(10)

        holder = threading.Thread(target=hold_lock)
        holder.start()
        self.addCleanup(holder.join)
        self.addCleanup(release.set)
        self.assertTrue(locked_ready.wait(5))

        seen: dict[str, object] = {}

        def on_event(event: Event) -> None:
            if event["event"] == "url":
                seen["live_slot"] = self.store.slot_raw()
                self.send(cmd="code", value="GOOD")

        added = self.run_adder({"login_email": NEW, "login_code": "GOOD"}, on_event)
        release.set()
        self.assertEqual(added.email, NEW)
        self.assertNotIn("waiting", self.kinds())
        self.assertEqual(seen["live_slot"], self.original)
        self.assert_slot_untouched()

    def test_without_a_previous_login_the_new_one_activates_the_cli_slot(self) -> None:
        with self.store.locked():
            self.store.clear_slot()
        self.original = None
        self.run_adder({"login_email": NEW, "login_auto_after": 0.1})
        slot = self.store.slot_raw()
        assert slot is not None
        self.assertEqual(parse_login(slot).email, NEW)


if __name__ == "__main__":
    unittest.main()
