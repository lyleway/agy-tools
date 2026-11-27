"""The app's login follows automatic switches inside the rotation, and nothing else touches it."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from unittest import mock

from agylib.app_login import APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE, AppLoginSync
from agylib.errors import AccountError
from agylib.selection import Choice
from agylib.token_slot import email_of
from tests.scenario import Scenario, quota_event
from tests.support import ACCOUNTS, FakeKeychain, app_login_of, make_token, sign_in_app

A, B, C = ACCOUNTS
ROTATION = [A, B]
NOT_SYNCED = "没有同步 app 登录："
AGYLIB = Path(__file__).resolve().parent.parent / "agylib"
EXHAUSTED_SESSION: list[dict[str, object]] = [
    {"events": [quota_event()], "exit_after": 1.3, "exit_code": 7}
]


class AppLoginSyncTest(unittest.TestCase):
    def setUp(self) -> None:
        self.keychain = FakeKeychain()
        self.backups = {B: make_token(B, access="backup")}
        self.sync = AppLoginSync(self.keychain, self.backups.get)

    def sign_in(self, email: str) -> str:
        login = sign_in_app(self.keychain, email)
        self.keychain.writes.clear()
        return login

    def assert_left_alone(self, result: str, reason: str, login: str | None) -> None:
        self.assertEqual(self.keychain.writes, [])
        self.assertEqual(app_login_of(self.keychain), login)
        self.assertTrue(result.startswith(NOT_SYNCED), result)
        self.assertIn(reason, result)

    def test_moves_the_app_login_from_the_exhausted_account_to_the_chosen_one(self) -> None:
        self.sign_in(A)
        result = self.sync.follow(A, B, ROTATION)
        self.assertEqual(result, f"已把 app 登录从 {A} 换到 {B}")
        self.assertEqual(
            self.keychain.writes, [(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT, self.backups[B])]
        )
        self.assertEqual(email_of(app_login_of(self.keychain) or ""), B)

    def test_an_account_outside_the_rotation_never_gets_the_app(self) -> None:
        login = self.sign_in(A)
        for previous, chosen in ((A, C), (C, B)):
            with self.subTest(previous=previous, chosen=chosen):
                result = self.sync.follow(previous, chosen, ROTATION)
                self.assert_left_alone(result, "不在自动轮换名单内", login)

    def test_a_login_the_user_chose_by_hand_is_left_alone(self) -> None:
        login = self.sign_in(C)
        result = self.sync.follow(A, B, ROTATION)
        self.assert_left_alone(result, f"app 登录的是 {C}，不是刚耗尽额度的 {A}", login)

    def test_a_signed_out_app_is_left_alone(self) -> None:
        result = self.sync.follow(A, B, ROTATION)
        self.assert_left_alone(result, "app 当前没有登录", None)

    def test_a_damaged_app_login_is_left_alone(self) -> None:
        damaged = "go-keyring-base64:@@@"
        self.keychain.items[(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)] = damaged
        self.assert_left_alone(self.sync.follow(A, B, ROTATION), "损坏", damaged)

    def test_a_chosen_account_without_a_saved_login_is_left_alone(self) -> None:
        login = self.sign_in(A)
        self.backups.clear()
        result = self.sync.follow(A, B, ROTATION)
        self.assert_left_alone(result, f"找不到 {B} 保存的登录信息", login)

    def test_a_login_that_changes_while_deciding_is_not_overwritten(self) -> None:
        self.sign_in(A)
        signed_in_elsewhere = make_token(C)

        def backup_of(email: str) -> str | None:
            # The user signs the app in elsewhere between our check and our write.
            self.keychain.items[(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)] = signed_in_elsewhere
            return self.backups[email]

        result = AppLoginSync(self.keychain, backup_of).follow(A, B, ROTATION)
        self.assert_left_alone(result, "刚刚被改动", signed_in_elsewhere)

    def test_a_write_that_did_not_stick_is_reported_and_not_retried(self) -> None:
        lossy = FakeKeychain(corrupt_writes=True)
        lossy.items[(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)] = make_token(A, access="app")
        result = AppLoginSync(lossy, self.backups.get).follow(A, B, ROTATION)
        self.assertTrue(result.startswith(NOT_SYNCED), result)
        self.assertIn("写完后再读出来不一样", result)
        # A second write could land on top of a login the user just made.
        self.assertEqual(len(lossy.writes), 1)

    def test_credential_store_failures_are_reported_and_never_raised(self) -> None:
        self.sign_in(A)
        for operation in ("read", "write"):
            with (
                self.subTest(operation=operation),
                mock.patch.object(
                    self.keychain, operation, side_effect=AccountError("钥匙串不可用")
                ),
            ):
                result = self.sync.follow(A, B, ROTATION)
            self.assertTrue(result.startswith(NOT_SYNCED), result)
            self.assertIn("钥匙串不可用", result)


class SingleWriterTest(unittest.TestCase):
    """Only `app_login.py` may write the app's login; every other module is kept off it."""

    @staticmethod
    def sources() -> dict[str, str]:
        return {
            path.relative_to(AGYLIB).as_posix(): path.read_text(encoding="utf-8")
            for path in AGYLIB.rglob("*.py")
        }

    @staticmethod
    def operations_on_the_app_login(source: str) -> list[str]:
        """Credential-store methods handed the app login's location as an argument."""
        location = {"APP_LOGIN_SERVICE", "APP_LOGIN_ACCOUNT"}
        return sorted(
            node.func.attr
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and any(isinstance(arg, ast.Name) and arg.id in location for arg in node.args)
        )

    def test_the_app_login_is_written_in_one_place_and_only_read_elsewhere(self) -> None:
        operations = {
            name: found
            for name, source in self.sources().items()
            if (found := self.operations_on_the_app_login(source))
        }
        self.assertEqual(operations, {"accounts.py": ["read"], "app_login.py": ["read", "write"]})

    def test_no_other_module_spells_out_where_the_app_login_lives(self) -> None:
        spelled = {name for name, source in self.sources().items() if '"antigravity"' in source}
        self.assertEqual(spelled, {"app_login.py"})


class AutomaticSwitchTest(unittest.TestCase):
    """What a supervised session's automatic switch does to the app's login."""

    def switching_scenario(self, app_account: str, rotation: list[str]) -> Scenario:
        return Scenario(
            self,
            [{"events": [quota_event()]}, {"exit_after": 0.2}],
            [Choice(B, 90)],
            pool=lambda: rotation,
            app_account=app_account,
        )

    def test_the_app_follows_the_session_to_the_account_it_switched_to(self) -> None:
        s = self.switching_scenario(A, ROTATION)
        s.run()
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, B])
        self.assertEqual(s.app_login_raw(), make_token(B, access="backup"))
        self.assertIn(f"已把 app 登录从 {A} 换到 {B}", s.journal())

    def test_an_app_signed_in_to_an_account_outside_the_rotation_is_left_alone(self) -> None:
        s = self.switching_scenario(C, ROTATION)
        before = s.app_login_raw()
        s.run()
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, B])
        self.assertEqual(s.app_login_raw(), before)
        self.assertIn(f"{NOT_SYNCED}app 登录的是 {C}", s.journal())

    def test_a_session_with_no_account_left_does_not_touch_the_app(self) -> None:
        s = Scenario(self, EXHAUSTED_SESSION, app_account=A)
        before = s.app_login_raw()
        s.run()
        self.assertEqual(len(s.launches()), 1)
        self.assertEqual(s.app_login_raw(), before)
        self.assertNotIn("app 登录", s.journal())

    def test_a_pinned_session_never_touches_the_app(self) -> None:
        s = Scenario(self, EXHAUSTED_SESSION, [Choice(C, 90)], anchor=B, pinned=True, app_account=B)
        before = s.app_login_raw()
        s.run()
        self.assertEqual(s.pick_calls, [])
        self.assertEqual(s.app_login_raw(), before)
        self.assertNotIn("app 登录", s.journal())


if __name__ == "__main__":
    unittest.main()
