"""ProbeHome: the private gemini dir an account's quota is asked in."""

from __future__ import annotations

import stat
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

from agylib import probe_home
from agylib.errors import AccountError, ProbeCancelledError
from agylib.probe_home import ProbeHome
from agylib.token_slot import decode_login_payload, token_signature
from tests.support import make_token
from tests.tmpdir import TempDirTestCase

EMAIL = "a@x.com"


class ProbeHomeTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.root = self.tmp / "homes"
        self.installation_id = self.tmp / "installation_id"
        patcher = mock.patch.object(probe_home, "INSTALLATION_ID_FILE", self.installation_id)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _token_file(self, home: ProbeHome) -> Path:
        return home.path / "antigravity-cli" / "antigravity-oauth-token"

    def _access_token(self, home: ProbeHome) -> str:
        raw = self._token_file(home).read_text(encoding="utf-8")
        return token_signature(raw)[1]

    def test_the_folder_name_hides_the_address_and_ignores_its_case(self) -> None:
        home = ProbeHome("Someone@Example.com", self.root)
        self.assertNotIn("omeone", str(home.path))
        self.assertEqual(home.path, ProbeHome("someone@example.COM", self.root).path)
        self.assertNotEqual(home.path, ProbeHome("other@example.com", self.root).path)

    def test_prepare_stores_the_login_privately_and_shares_the_installation_id(self) -> None:
        self.installation_id.write_text("install-1", encoding="utf-8")
        home = ProbeHome(EMAIL, self.root)
        home.prepare(make_token(EMAIL, access="seed"))
        token_file = self._token_file(home)
        self.assertEqual(
            decode_login_payload(token_file.read_text(encoding="utf-8"))["id_token_email"], EMAIL
        )
        if sys.platform != "win32":
            self.assertEqual(stat.S_IMODE(token_file.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(home.path.stat().st_mode), 0o700)
        shared = home.path / "antigravity-cli" / "installation_id"
        self.assertEqual(shared.read_text(encoding="utf-8"), "install-1")

    def test_a_missing_installation_id_does_not_stop_the_preparation(self) -> None:
        home = ProbeHome(EMAIL, self.root)
        home.prepare(make_token(EMAIL))
        self.assertTrue(self._token_file(home).is_file())
        self.assertFalse((home.path / "antigravity-cli" / "installation_id").exists())

    def test_the_login_agy_refreshed_is_not_overwritten_by_the_same_sign_in(self) -> None:
        home = ProbeHome(EMAIL, self.root)
        home.prepare(make_token(EMAIL, access="seed"))
        home.prepare(make_token(EMAIL, access="seed"))
        refreshed = make_token(EMAIL, access="refreshed-by-agy")
        self._token_file(home).write_text(_file_form(refreshed), encoding="utf-8")
        home.prepare(make_token(EMAIL, access="stale-backup"))
        self.assertEqual(self._access_token(home), "refreshed-by-agy")

    def test_a_new_sign_in_replaces_the_stored_login(self) -> None:
        home = ProbeHome(EMAIL, self.root)
        home.prepare(make_token(EMAIL, refresh="first"))
        home.prepare(make_token(EMAIL, access="renewed", refresh="second"))
        raw = self._token_file(home).read_text(encoding="utf-8")
        self.assertEqual(token_signature(raw)[:2], ("second", "renewed"))

    def test_a_damaged_login_is_replaced(self) -> None:
        home = ProbeHome(EMAIL, self.root)
        home.prepare(make_token(EMAIL, access="seed"))
        self._token_file(home).write_text("not json", encoding="utf-8")
        home.prepare(make_token(EMAIL, access="seed"))
        self.assertEqual(self._access_token(home), "seed")

    def test_only_one_holder_at_a_time_and_the_waiter_is_told(self) -> None:
        holder, waiter = ProbeHome(EMAIL, self.root), ProbeHome(EMAIL, self.root)
        waited = mock.Mock()
        with (
            holder.exclusive(),
            mock.patch.object(probe_home, "LOCK_TIMEOUT_SECONDS", 0.3),
            self.assertRaises(AccountError),
            waiter.exclusive(waited),
        ):
            self.fail("two holders at once")
        waited.assert_called_once_with()
        with waiter.exclusive():  # released by the first holder
            pass

    def test_accounts_do_not_wait_for_each_other(self) -> None:
        with (
            ProbeHome("a@x.com", self.root).exclusive(),
            ProbeHome("b@x.com", self.root).exclusive(),
        ):
            pass

    def test_a_cancelled_wait_stops_at_once(self) -> None:
        cancel = threading.Event()
        cancel.set()
        with (
            ProbeHome(EMAIL, self.root).exclusive(),
            self.assertRaises(ProbeCancelledError),
            ProbeHome(EMAIL, self.root).exclusive(cancel=cancel),
        ):
            self.fail("cancelled but still entered")

    def test_discard_removes_the_home_with_the_login_inside(self) -> None:
        home = ProbeHome(EMAIL, self.root)
        home.prepare(make_token(EMAIL))
        home.discard()
        self.assertFalse(home.path.exists())
        home.discard()  # nothing left: not an error


def _file_form(raw: str) -> str:
    from agylib.token_slot import format_file_slot

    return format_file_slot(raw)


if __name__ == "__main__":
    unittest.main()
