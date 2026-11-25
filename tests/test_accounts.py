from __future__ import annotations

import base64
import json
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import AbstractContextManager
from pathlib import Path
from unittest import mock

from agylib.accounts import (
    BACKUP_SERVICE,
    SLOT_ACCOUNT,
    SLOT_SERVICE,
    AccountError,
    AccountStore,
    MacKeychain,
    RotationPool,
    email_of,
    load_accounts,
    load_rotation_pool,
    parse_login,
)
from tests.support import FakeKeychain, make_token

ALL = ["a@x.com", "b@x.com", "c@x.com"]


class EmailOfTest(unittest.TestCase):
    def test_prefixed_and_bare_values(self) -> None:
        token = make_token("a@x.com")
        self.assertEqual(email_of(token), "a@x.com")
        self.assertEqual(email_of(token.removeprefix("go-keyring-base64:")), "a@x.com")
        self.assertEqual(email_of(f"  {token}\n"), "a@x.com")

    def test_missing_email_is_unknown(self) -> None:
        self.assertEqual(email_of(make_token("")), "unknown")

    def test_garbage_raises(self) -> None:
        # empty payload, non-JSON, malformed JSON, JSON that is not an object
        for raw in ("go-keyring-base64:@@@", "go-keyring-base64:bm90LWpzb24=", "e1syXX0=", "WzFd"):
            with self.assertRaises(AccountError, msg=raw):
                email_of(raw)


class ParseLoginTest(unittest.TestCase):
    def test_reads_email_and_how_the_account_signed_in(self) -> None:
        login = parse_login(make_token("a@x.com"))
        self.assertEqual((login.email, login.auth_method), ("a@x.com", "oauth"))

    def test_reads_raw_json_slot_without_base64_prefix(self) -> None:
        raw = json.dumps(
            {
                "id_token_email": "win@x.com",
                "auth_method": "consumer",
                "token": {"refresh_token": "rt-win"},
            }
        )
        login = parse_login(raw)
        self.assertEqual(
            (login.email, login.auth_method, login.refresh_token),
            ("win@x.com", "consumer", "rt-win"),
        )

    def test_missing_method_is_empty(self) -> None:
        payload = base64.b64encode(json.dumps({"id_token_email": "a@x.com"}).encode()).decode()
        self.assertEqual(parse_login(payload).auth_method, "")


class LoadAccountsTest(unittest.TestCase):
    def test_skips_blank_lines_and_whitespace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "accounts.txt"
            path.write_text("a@x.com\n\n  b@x.com  \n\n", encoding="utf-8")
            self.assertEqual(load_accounts(path), ["a@x.com", "b@x.com"])

    def test_missing_file_is_empty(self) -> None:
        self.assertEqual(load_accounts(Path("/nonexistent/accounts.txt")), [])


class RotationPoolTest(unittest.TestCase):
    def pool(self, accounts: str, manual_only: str | None) -> RotationPool:
        with tempfile.TemporaryDirectory() as tmp:
            accounts_file, manual_file = Path(tmp) / "accounts.txt", Path(tmp) / "manual.txt"
            accounts_file.write_text(accounts, encoding="utf-8")
            if manual_only is not None:
                manual_file.write_text(manual_only, encoding="utf-8")
            return load_rotation_pool(accounts_file, manual_file)

    def test_manual_only_accounts_are_taken_out_of_the_rotation(self) -> None:
        pool = self.pool("a@x.com\nb@x.com\nc@x.com\n", "b@x.com\n")
        self.assertEqual((pool.accounts, pool.manual_only), (["a@x.com", "c@x.com"], {"b@x.com"}))

    def test_without_a_manual_only_file_every_account_rotates(self) -> None:
        pool = self.pool("a@x.com\nb@x.com\n", None)
        self.assertEqual((pool.accounts, pool.manual_only), (["a@x.com", "b@x.com"], frozenset()))

    def test_a_manual_only_account_missing_from_the_list_changes_nothing(self) -> None:
        self.assertEqual(self.pool("a@x.com\n", "z@x.com\n").accounts, ["a@x.com"])


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.lock_path = Path(self._tmp.name) / "slot.lock"
        self.keychain = FakeKeychain()
        self.keychain.seed(ALL, live="a@x.com")
        self.store = AccountStore(self.keychain, self.lock_path)

    def test_current_email(self) -> None:
        self.assertEqual(self.store.current_email(), "a@x.com")
        del self.keychain.items[(SLOT_SERVICE, SLOT_ACCOUNT)]
        self.assertIsNone(self.store.current_email())

    def test_activate_copies_backup_into_slot(self) -> None:
        with self.store.locked():
            self.store.activate("b@x.com")
        self.assertEqual(self.store.current_email(), "b@x.com")
        self.assertEqual(
            self.keychain.items[(SLOT_SERVICE, SLOT_ACCOUNT)],
            self.keychain.items[(BACKUP_SERVICE, "b@x.com")],
        )

    def test_activate_without_backup_raises_and_keeps_slot(self) -> None:
        with self.store.locked(), self.assertRaises(AccountError) as caught:
            self.store.activate("nobody@x.com")
        self.assertEqual(self.store.current_email(), "a@x.com")
        # The message names the account and what to do about it, in the app's own words.
        self.assertIn("nobody@x.com", str(caught.exception))
        self.assertIn("重新登录", str(caught.exception))

    def test_write_requires_lock(self) -> None:
        with self.assertRaises(RuntimeError):
            self.store.write_slot(make_token("b@x.com"))
        self.assertEqual(self.keychain.writes, [])

    def test_write_is_verified_by_reading_back(self) -> None:
        store = AccountStore(FakeKeychain(corrupt_writes=True), self.lock_path)
        with store.locked(), self.assertRaises(AccountError):
            store.write_slot(make_token("b@x.com"))

    def test_clear_slot_signs_out_and_requires_the_lock(self) -> None:
        with self.assertRaises(RuntimeError):
            self.store.clear_slot()
        with self.store.locked():
            self.store.clear_slot()
            self.store.clear_slot()  # already empty is fine
        self.assertIsNone(self.store.slot_raw())

    def test_backup_round_trip_and_delete(self) -> None:
        token = make_token("new@x.com")
        self.store.write_backup("new@x.com", token)
        self.assertEqual(self.store.backup_raw("new@x.com"), token)
        self.store.delete_backup("new@x.com")
        self.assertIsNone(self.store.backup_raw("new@x.com"))

    def test_backup_write_is_verified_by_reading_back(self) -> None:
        store = AccountStore(FakeKeychain(corrupt_writes=True), self.lock_path)
        with self.assertRaises(AccountError):
            store.write_backup("new@x.com", make_token("new@x.com"))


class LockTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.lock_path = Path(self._tmp.name) / "nested" / "slot.lock"

    def _store(self) -> AccountStore:
        return AccountStore(FakeKeychain(), self.lock_path)

    def test_second_holder_times_out_while_first_holds(self) -> None:
        first, second = self._store(), self._store()
        with first.locked(), self.assertRaises(AccountError), second.locked(timeout=0.3):
            self.fail("lock was not exclusive")

    def test_released_after_exit_and_after_exception(self) -> None:
        first, second = self._store(), self._store()
        with self.assertRaises(ValueError), first.locked():
            raise ValueError
        with second.locked(timeout=1):
            pass

    def test_waiter_gets_lock_once_holder_releases(self) -> None:
        first, second = self._store(), self._store()
        waited: list[bool] = []
        acquired = threading.Event()

        def waiter() -> None:
            with second.locked(timeout=5, on_wait=lambda: waited.append(True)):
                acquired.set()

        with first.locked():
            thread = threading.Thread(target=waiter)
            thread.start()
            self.assertFalse(acquired.wait(0.4))
        thread.join(5)
        self.assertTrue(acquired.is_set())
        self.assertEqual(waited, [True])

    def test_nesting_is_a_noop(self) -> None:
        store = self._store()
        with store.locked(), store.locked(timeout=0.2):
            pass

    def test_interactive_waiter_goes_before_an_earlier_background_waiter(self) -> None:
        holder, background, interactive = self._store(), self._store(), self._store()
        order: list[str] = []
        queued = threading.Event()

        def background_waiter() -> None:
            with background.locked(timeout=10, background=True):
                order.append("background")

        def interactive_waiter() -> None:
            with interactive.locked(timeout=10, on_wait=queued.set):
                order.append("interactive")

        with holder.locked():
            first = threading.Thread(target=background_waiter)
            first.start()
            time.sleep(0.3)  # the background caller has been polling for a while
            second = threading.Thread(target=interactive_waiter)
            second.start()
            self.assertTrue(queued.wait(5))
        first.join(10)
        second.join(10)
        self.assertEqual(order, ["interactive", "background"])

    def test_contended_tells_a_background_holder_to_let_go(self) -> None:
        holder, interactive = self._store(), self._store()
        queued, done = threading.Event(), threading.Event()

        def interactive_waiter() -> None:
            with interactive.locked(timeout=10, on_wait=queued.set):
                done.set()

        with holder.locked(background=True):
            self.assertFalse(holder.contended())
            thread = threading.Thread(target=interactive_waiter)
            thread.start()
            self.assertTrue(queued.wait(5))
            self.assertTrue(holder.contended())
        thread.join(10)
        self.assertTrue(done.is_set())
        self.assertFalse(holder.contended())

    def test_background_caller_takes_a_free_lock_at_once(self) -> None:
        with self._store().locked(timeout=0.5, background=True):
            pass


class MacKeychainRefusalTest(unittest.TestCase):
    """`security` explains a refusal in its own words; those belong in `detail`, not the message."""

    REASON = "User interaction is not allowed."

    def refusing(self) -> AbstractContextManager[mock.MagicMock]:
        done = subprocess.CompletedProcess(["security"], 36, "", f"security: {self.REASON} s3cret")
        return mock.patch("agylib._platform.darwin.subprocess.run", return_value=done)

    def test_a_refused_write(self) -> None:
        with self.refusing(), self.assertRaises(AccountError) as caught:
            MacKeychain().write("svc", "acct", "s3cret")
        self.assertNotIn(self.REASON, str(caught.exception))
        self.assertIn(self.REASON, caught.exception.detail)
        self.assertNotIn("s3cret", caught.exception.detail)

    def test_a_refused_delete(self) -> None:
        with self.refusing(), self.assertRaises(AccountError) as caught:
            MacKeychain().delete("svc", "acct")
        self.assertNotIn(self.REASON, str(caught.exception))
        self.assertIn(self.REASON, caught.exception.detail)


class MacKeychainValidationTest(unittest.TestCase):
    def test_unsafe_text_is_rejected_before_shelling_out(self) -> None:
        keychain = MacKeychain()
        for service, account, secret in (
            ("gemini", "antigravity", "it's"),
            ("gemini", "anti gravity", "ok"),
            ("gem'ini", "antigravity", "ok"),
            ("gemini", "antigravity", ""),
        ):
            with self.assertRaises(AccountError):
                keychain.write(service, account, secret)


if __name__ == "__main__":
    unittest.main()
