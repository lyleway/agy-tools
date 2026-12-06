"""Moving the Antigravity app to another account: what is asked, in what order, and what is left."""

from __future__ import annotations

import unittest

from agylib.app_login import APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE, AppLogin
from agylib.app_switch import AppSwitch, AppSwitchError
from agylib.errors import AccountError
from tests.support import (
    ACCOUNTS,
    FakeAntigravityApp,
    FakeKeychain,
    app_login_of,
    make_token,
    sign_in_app,
)

A, B, C = ACCOUNTS
APP_LOGIN_PLACE = (APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)


class AppSwitchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.keychain = FakeKeychain()
        self.app = FakeAntigravityApp(self.keychain)
        self.backups = {A: make_token(A, access="backup"), B: make_token(B, access="backup")}
        self.switch = AppSwitch(AppLogin(self.keychain, self.backups.get), self.app)
        self.signed_in_as_a = sign_in_app(self.keychain, A)
        self.keychain.writes.clear()

    def run_switch(self, email: str = B, *, agreed: bool = False) -> str:
        return self.switch.run(email, quit_running=agreed)

    def assert_nothing_changed(self) -> None:
        self.assertEqual(self.keychain.writes, [])
        self.assertEqual(app_login_of(self.keychain), self.signed_in_as_a)

    def test_a_closed_app_is_given_the_account_and_left_closed(self) -> None:
        self.assertEqual(self.run_switch(), "switched")
        self.assertEqual(self.keychain.writes, [(*APP_LOGIN_PLACE, self.backups[B])])
        self.assertEqual(self.app.calls, [])

    def test_a_running_app_is_not_quit_without_the_users_agreement(self) -> None:
        self.app.is_running = True
        self.assertEqual(self.run_switch(), "needs_quit")
        self.assert_nothing_changed()
        self.assertEqual(self.app.calls, [])
        self.assertTrue(self.app.is_running)

    def test_a_running_app_quits_first_and_opens_again_on_the_new_account(self) -> None:
        self.app.is_running = True
        self.assertEqual(self.run_switch(agreed=True), "reopened")
        # Each call carries the account the app's login named when it was made.
        self.assertEqual(self.app.calls, [("quit", A), ("open", B)])
        self.assertTrue(self.app.is_running)

    def test_agreement_to_quit_changes_nothing_for_an_app_that_has_since_closed(self) -> None:
        self.assertEqual(self.run_switch(agreed=True), "switched")
        self.assertEqual(self.app.calls, [])

    def test_an_app_that_will_not_leave_keeps_its_account_and_is_not_reopened(self) -> None:
        self.app.is_running = True
        self.app.leaves_when_asked = False
        with self.assertRaises(AppSwitchError) as stuck:
            self.run_switch(agreed=True)
        self.assertIn("Antigravity 没有退出，账号没有改动", str(stuck.exception))
        self.assert_nothing_changed()
        self.assertEqual(self.app.calls, [("quit", A)])

    def test_a_failed_request_to_quit_keeps_the_account(self) -> None:
        self.app.is_running = True
        self.app.quit_error = OSError("denied")
        with self.assertRaises(AppSwitchError) as refused:
            self.run_switch(agreed=True)
        self.assertIn("账号没有改动", str(refused.exception))
        self.assertIn("denied", refused.exception.detail)
        self.assert_nothing_changed()

    def test_an_app_that_cannot_be_looked_up_is_never_assumed_closed(self) -> None:
        self.app.listing_error = OSError("ps failed")
        with self.assertRaises(AppSwitchError) as unknown:
            self.run_switch()
        self.assertIn("没能确认 Antigravity 是否在运行", str(unknown.exception))
        self.assert_nothing_changed()

    def test_an_account_without_a_saved_login_is_refused_before_anything_is_quit(self) -> None:
        self.app.is_running = True
        with self.assertRaises(AccountError) as unsaved:
            self.run_switch(C, agreed=True)
        self.assertIn(f"找不到 {C} 保存的登录信息", str(unsaved.exception))
        self.assert_nothing_changed()
        self.assertEqual(self.app.calls, [])

    def test_a_signed_out_app_is_refused_before_anything_is_quit(self) -> None:
        self.keychain.items.pop(APP_LOGIN_PLACE)
        self.app.is_running = True
        with self.assertRaises(AppSwitchError) as signed_out:
            self.run_switch(agreed=True)
        self.assertIn("还没有登录账号", str(signed_out.exception))
        self.assertEqual(self.keychain.writes, [])
        self.assertEqual(self.app.calls, [])

    def test_an_app_already_on_the_account_is_left_as_it_is(self) -> None:
        self.app.is_running = True
        self.assertEqual(self.run_switch(A, agreed=True), "unchanged")
        self.assert_nothing_changed()
        self.assertEqual(self.app.calls, [])

    def test_a_login_made_while_the_app_quits_is_not_overwritten_and_the_app_comes_back(
        self,
    ) -> None:
        def user_signs_in_elsewhere() -> None:
            sign_in_app(self.keychain, C)

        self.app.is_running = True
        self.app.while_leaving = user_signs_in_elsewhere
        with self.assertRaises(AccountError) as changed:
            self.run_switch(agreed=True)
        self.assertIn("刚刚发生了变化", str(changed.exception))
        # Only the user's own sign-in was ever written.
        self.assertEqual(len(self.keychain.writes), 1)
        self.assertEqual(self.app.calls, [("quit", A), ("open", C)])

    def test_a_write_that_fails_after_the_quit_still_reopens_the_app(self) -> None:
        lossy = FakeKeychain(corrupt_writes=True)
        lossy.items[APP_LOGIN_PLACE] = self.signed_in_as_a
        # The fake app watches the healthy keychain: the lossy one holds a login nobody can read.
        app = FakeAntigravityApp(self.keychain, running=True)
        switch = AppSwitch(AppLogin(lossy, self.backups.get), app)
        with self.assertRaises(AccountError):
            switch.run(B, quit_running=True)
        self.assertEqual([call for call, _ in app.calls], ["quit", "open"])
        self.assertTrue(app.is_running)

    def test_an_app_that_cannot_be_reopened_says_the_account_was_switched(self) -> None:
        self.app.is_running = True
        self.app.open_error = OSError("no such app")
        with self.assertRaises(AppSwitchError) as closed:
            self.run_switch(agreed=True)
        self.assertIn("账号已经切换", str(closed.exception))
        self.assertIn("no such app", closed.exception.detail)
        self.assertEqual(self.keychain.writes, [(*APP_LOGIN_PLACE, self.backups[B])])


if __name__ == "__main__":
    unittest.main()
