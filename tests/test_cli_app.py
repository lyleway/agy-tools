"""agy-core's Antigravity app commands: the account list names the app's account, `app-switch`."""

from __future__ import annotations

import dataclasses

from agylib.accounts import BACKUP_SERVICE
from agylib.app_login import APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE
from agylib.token_slot import email_of
from tests.core_command import CoreCommandTest
from tests.support import ACCOUNTS, app_login_of, sign_in_app

A, B, C = ACCOUNTS


class AppAccountListTest(CoreCommandTest):
    def test_the_account_list_names_the_account_the_app_uses(self) -> None:
        sign_in_app(self.keychain, B)
        self.assertEqual(self.result("accounts")["app_email"], B)

    def test_a_signed_out_app_is_left_out(self) -> None:
        self.assertNotIn("app_email", self.result("accounts"))

    def test_a_damaged_app_login_is_left_out_instead_of_failing_the_list(self) -> None:
        self.keychain.write(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT, "go-keyring-base64:@@@")
        self.assertNotIn("app_email", self.result("accounts"))

    def test_an_app_that_cannot_be_switched_here_is_left_out(self) -> None:
        sign_in_app(self.keychain, B)
        self.env = dataclasses.replace(self.env, antigravity_app=None)
        self.assertNotIn("app_email", self.result("accounts"))


class AppSwitchCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()
        sign_in_app(self.keychain, A)

    def app_account(self) -> str:
        return email_of(app_login_of(self.keychain) or "")

    def test_a_closed_app_is_switched_without_being_touched(self) -> None:
        self.assertEqual(self.result("app-switch", B), {"status": "switched"})
        self.assertEqual(self.app_account(), B)
        self.assertEqual(self.app.calls, [])

    def test_a_running_app_is_quit_and_reopened_only_with_the_users_agreement(self) -> None:
        self.app.is_running = True
        self.assertEqual(self.result("app-switch", B), {"status": "needs_quit"})
        self.assertEqual(self.app_account(), A)
        self.assertEqual(self.app.calls, [])
        self.assertEqual(self.result("app-switch", B, "--quit-running"), {"status": "reopened"})
        self.assertEqual(self.app_account(), B)
        self.assertEqual(self.app.calls, [("quit", A), ("open", B)])

    def test_a_failure_is_worded_for_the_user_and_journals_its_cause(self) -> None:
        self.app.is_running = True
        self.app.leaves_when_asked = False
        code, out, _ = self.run_command("app-switch", B, "--quit-running")
        self.assertEqual(code, 1)
        (failure,) = self.lines(out)
        self.assertEqual(
            failure, {"error": "Antigravity 没有退出，账号没有改动，请自己退出 Antigravity 后再试"}
        )
        self.assertIn("still running after being asked to quit", self.journal())
        self.assertEqual(self.app_account(), A)

    def test_an_account_the_manager_has_no_login_for_is_refused(self) -> None:
        self.keychain.delete(BACKUP_SERVICE, C)
        code, out, _ = self.run_command("app-switch", C)
        self.assertEqual(code, 1)
        self.assertIn(f"找不到 {C} 保存的登录信息", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.app_account(), A)

    def test_a_system_that_cannot_control_the_app_says_so(self) -> None:
        self.env = dataclasses.replace(self.env, antigravity_app=None)
        code, out, _ = self.run_command("app-switch", B)
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(out), [{"error": "这个系统暂时不支持切换 Antigravity 的账号"}])
        self.assertEqual(self.app_account(), A)

    def journal(self) -> str:
        return self.env.journal_file.read_text(encoding="utf-8")
