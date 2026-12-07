"""The app's login is read freely and written in one guarded place, only when the user asks."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from unittest import mock

from agylib.app_login import APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE, AppLogin
from agylib.errors import AccountError
from tests.support import ACCOUNTS, FakeKeychain, app_login_of, make_token, sign_in_app

A, B, C = ACCOUNTS
AGYLIB = Path(__file__).resolve().parent.parent / "agylib"
APP_LOGIN_PLACE = (APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)


class AppLoginTest(unittest.TestCase):
    def setUp(self) -> None:
        self.keychain = FakeKeychain()
        self.backups = {B: make_token(B, access="backup")}
        self.login = AppLogin(self.keychain, self.backups.get)

    def sign_in(self, email: str) -> str:
        login = sign_in_app(self.keychain, email)
        self.keychain.writes.clear()
        return login

    def assert_refused(self, reason: str, *, replacing: str = A) -> None:
        with self.assertRaises(AccountError) as refused:
            self.login.hand_over(self.backups[B], replacing=replacing)
        self.assertIn(reason, str(refused.exception))

    def test_names_the_account_the_app_is_signed_in_as(self) -> None:
        self.sign_in(A)
        self.assertEqual(self.login.email(), A)

    def test_a_signed_out_app_has_no_account(self) -> None:
        self.assertIsNone(self.login.email())

    def test_the_login_can_be_taken_exactly_as_the_app_stores_it(self) -> None:
        stored = self.sign_in(A)
        self.assertEqual(self.login.held(), stored)

    def test_a_signed_out_app_holds_no_login(self) -> None:
        self.assertIsNone(self.login.held())
        self.keychain.items[APP_LOGIN_PLACE] = ""
        self.assertIsNone(self.login.held())

    def test_a_damaged_login_is_reported_with_its_cause_kept_for_the_journal(self) -> None:
        self.keychain.items[APP_LOGIN_PLACE] = "go-keyring-base64:@@@"
        with self.assertRaises(AccountError) as damaged:
            self.login.email()
        self.assertIn("Antigravity 的登录信息损坏了", str(damaged.exception))
        self.assertTrue(damaged.exception.detail)

    def test_an_account_is_handed_over_with_the_login_saved_for_it(self) -> None:
        self.assertEqual(self.login.saved(B), self.backups[B])

    def test_an_account_without_a_saved_login_cannot_be_handed_the_app(self) -> None:
        with self.assertRaises(AccountError) as unsaved:
            self.login.saved(C)
        self.assertIn(f"找不到 {C} 保存的登录信息", str(unsaved.exception))

    def test_hands_the_app_over_to_the_login_it_is_given(self) -> None:
        self.sign_in(A)
        self.login.hand_over(self.backups[B], replacing=A)
        self.assertEqual(self.keychain.writes, [(*APP_LOGIN_PLACE, self.backups[B])])
        self.assertEqual(self.login.email(), B)

    def test_a_login_other_than_the_one_shown_is_left_alone(self) -> None:
        shown_elsewhere = self.sign_in(C)
        self.assert_refused("刚刚发生了变化")
        self.assertEqual(self.keychain.writes, [])
        self.assertEqual(app_login_of(self.keychain), shown_elsewhere)

    def test_a_signed_out_app_is_never_given_a_login(self) -> None:
        self.assert_refused("刚刚发生了变化")
        self.assertEqual(self.keychain.writes, [])
        self.assertIsNone(app_login_of(self.keychain))

    def test_a_write_that_did_not_stick_is_reported_and_not_retried(self) -> None:
        lossy = FakeKeychain(corrupt_writes=True)
        lossy.items[APP_LOGIN_PLACE] = make_token(A, access="app")
        with self.assertRaises(AccountError) as unstuck:
            AppLogin(lossy, self.backups.get).hand_over(self.backups[B], replacing=A)
        self.assertIn("没能让 Antigravity 改用新账号", str(unstuck.exception))
        # A second write could land on top of a login the user has just made.
        self.assertEqual(len(lossy.writes), 1)

    def test_credential_store_failures_are_reported_as_they_are(self) -> None:
        self.sign_in(A)
        for operation in ("read", "write"):
            with (
                self.subTest(operation=operation),
                mock.patch.object(
                    self.keychain, operation, side_effect=AccountError("钥匙串不可用")
                ),
            ):
                self.assert_refused("钥匙串不可用")


class SingleWriterTest(unittest.TestCase):
    """Only `app_login.py` writes the app's login, and only switching the app itself reaches it.

    No CLI session's automatic switching does: the supervisor, the launcher and the choice of an
    account know nothing of the app.
    """

    @staticmethod
    def sources() -> dict[str, ast.Module]:
        return {
            path.relative_to(AGYLIB).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
            for path in AGYLIB.rglob("*.py")
        }

    @staticmethod
    def operations_on_the_app_login(tree: ast.Module) -> list[str]:
        """Credential-store methods handed the app login's location as an argument."""
        location = {"APP_LOGIN_SERVICE", "APP_LOGIN_ACCOUNT"}
        return sorted(
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and any(isinstance(arg, ast.Name) and arg.id in location for arg in node.args)
        )

    @staticmethod
    def imports_of(tree: ast.Module, modules: set[str]) -> set[str]:
        return {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module in modules
        }

    def test_the_app_login_is_written_in_one_place_and_only_read_elsewhere(self) -> None:
        operations = {
            name: found
            for name, tree in self.sources().items()
            if (found := self.operations_on_the_app_login(tree))
        }
        self.assertEqual(operations, {"accounts.py": ["read"], "app_login.py": ["read", "write"]})

    def test_no_other_module_spells_out_where_the_app_login_lives(self) -> None:
        spelled = {
            name
            for name, tree in self.sources().items()
            if any(
                isinstance(node, ast.Constant) and node.value == APP_LOGIN_ACCOUNT
                for node in ast.walk(tree)
            )
        }
        self.assertEqual(spelled, {"app_login.py"})

    def test_only_switching_the_app_itself_reaches_the_app(self) -> None:
        guarded = {"agylib.app_login", "agylib.app_switch"}
        importers = {
            name: found
            for name, tree in self.sources().items()
            if (found := self.imports_of(tree, guarded))
        }
        self.assertEqual(
            importers,
            {
                "accounts.py": {"agylib.app_login"},
                "app_auto.py": {"agylib.app_switch"},
                "app_switch.py": {"agylib.app_login"},
                "cli_app.py": {"agylib.app_login", "agylib.app_switch"},
            },
        )


if __name__ == "__main__":
    unittest.main()
