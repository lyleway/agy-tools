"""agy-core's Antigravity app commands: the app's account, `app-switch`, and switching by itself."""

from __future__ import annotations

import dataclasses
import json
import threading
import unittest
from unittest import mock

from agylib import cli_app
from agylib.accounts import BACKUP_SERVICE
from agylib.app_auto import AppAutoSwitch, AutoEvent
from agylib.app_login import APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE
from agylib.catalog import Model, ModelCatalog
from agylib.errors import AccountError
from agylib.state_file import try_exclusive
from agylib.token_slot import email_of
from tests.core_command import CoreCommandTest
from tests.fake_language_server import FakeLanguageServer, Shown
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

    def test_a_login_left_behind_by_an_app_that_is_gone_is_left_out(self) -> None:
        sign_in_app(self.keychain, B)
        self.app.is_installed = False
        self.assertNotIn("app_email", self.result("accounts"))

    def test_an_app_that_cannot_be_looked_up_is_believed_to_be_there(self) -> None:
        sign_in_app(self.keychain, B)
        self.app.installed_error = OSError("osascript failed")
        self.assertEqual(self.result("accounts")["app_email"], B)

    def test_a_signed_out_app_is_not_looked_up_at_all(self) -> None:
        self.app.installed_error = OSError("never asked")
        self.assertNotIn("app_email", self.result("accounts"))


class AppAutoGroupCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()
        sign_in_app(self.keychain, A)
        self.set_groups({A: "Pro", B: "Pro", C: "Free"})

    def test_the_group_chosen_is_stored_and_listed_with_the_apps_account(self) -> None:
        self.assertEqual(self.result("app-auto-group", "--name=Pro"), {"group": "Pro"})
        self.assertEqual(self.result("accounts")["app_auto_group"], "Pro")

    def test_nothing_is_chosen_to_begin_with(self) -> None:
        self.assertNotIn("app_auto_group", self.result("accounts"))

    def test_a_name_is_spelled_as_the_existing_group_is(self) -> None:
        self.assertEqual(self.result("app-auto-group", "--name=  pRO "), {"group": "Pro"})

    def test_only_a_group_that_exists_can_be_chosen(self) -> None:
        code, out, _ = self.run_command("app-auto-group", "--name=Nope")
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(out), [{"error": "没有名为「Nope」的分组"}])
        self.assertNotIn("app_auto_group", self.result("accounts"))

    def test_a_blank_name_turns_the_switching_off(self) -> None:
        self.result("app-auto-group", "--name=Pro")
        self.assertEqual(self.result("app-auto-group", "--name="), {"group": None})
        self.assertNotIn("app_auto_group", self.result("accounts"))

    def test_a_group_that_has_gone_is_no_longer_listed(self) -> None:
        self.result("app-auto-group", "--name=Free")
        self.set_groups({A: "Pro", B: "Pro"})
        self.assertNotIn("app_auto_group", self.result("accounts"))

    def test_choosing_a_group_leaves_the_groups_of_the_cli_sessions_alone(self) -> None:
        before = self.env.rotation_groups_file.read_text(encoding="utf-8")
        self.result("app-auto-group", "--name=Pro")
        self.assertEqual(self.env.rotation_groups_file.read_text(encoding="utf-8"), before)
        self.assertEqual(json.loads(before), {A: "Pro", B: "Pro", C: "Free"})

    def test_the_choice_is_left_out_where_the_app_cannot_be_switched(self) -> None:
        self.result("app-auto-group", "--name=Pro")
        self.env = dataclasses.replace(self.env, antigravity_app=None)
        self.assertNotIn("app_auto_group", self.result("accounts"))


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

    def test_a_running_app_whose_server_answers_is_moved_without_being_quit(self) -> None:
        self.app.is_running = True
        server = FakeLanguageServer(self.keychain, {A: Shown(), B: Shown()})
        self.addCleanup(server.close)
        server.announce(self.env.app_daemon_dir)
        self.assertEqual(self.result("app-switch", B), {"status": "live"})
        self.assertEqual(self.app_account(), B)
        self.assertEqual(self.app.calls, [])

    def test_a_switch_gives_way_to_a_check_that_takes_too_long(self) -> None:
        with (
            mock.patch.object(cli_app, "_TURN_WAIT_SECONDS", 0.05),
            try_exclusive(self.env.app_auto_lock) as held,
        ):
            self.assertTrue(held)
            code, out, _ = self.run_command("app-switch", B)
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(out), [{"error": "Antigravity 正在自动换号，请稍后再试"}])
        self.assertEqual(self.app_account(), A)
        self.assertEqual(self.result("app-switch", B), {"status": "switched"})

    def test_a_switch_waits_for_the_check_under_way_to_end(self) -> None:
        holding, release = threading.Event(), threading.Event()

        def check_under_way() -> None:
            with try_exclusive(self.env.app_auto_lock):
                holding.set()
                release.wait(5)

        thread = threading.Thread(target=check_under_way)
        thread.start()
        self.addCleanup(thread.join)
        self.assertTrue(holding.wait(5))
        threading.Timer(0.2, release.set).start()
        self.assertEqual(self.result("app-switch", B), {"status": "switched"})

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


class WatchAppCommandTest(CoreCommandTest):
    """`app-auto`: looks every so often until the manager that started it is gone."""

    def setUp(self) -> None:
        super().setUp()
        sign_in_app(self.keychain, A)

    def watch(self, *, rounds: int) -> tuple[int, list[dict[str, object]]]:
        # The parent is the same for `rounds` looks, then it is gone.
        parents = [100] * (rounds + 1) + [1]
        with (
            mock.patch("agylib.cli_app.os.getppid", side_effect=parents),
            mock.patch("agylib.cli_app.time.sleep") as slept,
        ):
            code, out, _ = self.run_command("app-auto")
        self.assertEqual(slept.call_count, rounds)
        return code, self.lines(out)

    def test_it_looks_once_a_round_and_says_nothing_while_there_is_nothing_to_say(self) -> None:
        with mock.patch.object(AppAutoSwitch, "check", return_value=None) as check:
            self.assertEqual(self.watch(rounds=3), (0, []))
        self.assertEqual(check.call_count, 3)

    def test_what_a_look_finds_is_passed_on_as_an_event(self) -> None:
        found = AutoEvent("switched", "已自动换到 b@x.com", B)
        with mock.patch.object(AppAutoSwitch, "check", side_effect=[None, found]):
            code, lines = self.watch(rounds=2)
        self.assertEqual(code, 0)
        self.assertEqual(
            lines, [{"event": "switched", "message": "已自动换到 b@x.com", "email": B}]
        )

    def test_a_failed_look_is_journaled_and_the_next_one_goes_on(self) -> None:
        failure = AccountError("没能读取账号", "keychain said no")
        with mock.patch.object(AppAutoSwitch, "check", side_effect=[failure, None]) as check:
            self.assertEqual(self.watch(rounds=2), (0, []))
        self.assertEqual(check.call_count, 2)
        self.assertIn("keychain said no", self.env.journal_file.read_text(encoding="utf-8"))

    def test_only_one_manager_looks_at_a_time(self) -> None:
        with (
            try_exclusive(self.env.app_auto_lock),
            mock.patch.object(AppAutoSwitch, "check") as check,
        ):
            self.assertEqual(self.watch(rounds=2), (0, []))
        check.assert_not_called()

    def test_a_system_that_cannot_control_the_app_says_so(self) -> None:
        self.env = dataclasses.replace(self.env, antigravity_app=None)
        code, out, _ = self.run_command("app-auto")
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(out), [{"error": "这个系统暂时不支持切换 Antigravity 的账号"}])


class AutoSourcesTest(CoreCommandTest):
    """What each look reads: the group's members, and whether a candidate offers the models."""

    def test_the_members_are_those_of_the_group_in_roster_order(self) -> None:
        self.set_groups({B: "Pro", A: "Pro", C: "Free"})
        sources = cli_app._sources(self.env)
        self.assertEqual(sources.members("Pro"), (A, B))
        self.assertEqual(sources.members("Gone"), ())

    def test_the_chosen_group_is_read_afresh_every_time(self) -> None:
        sources = cli_app._sources(self.env)
        self.assertIsNone(sources.group())
        self.set_groups({A: "Pro", B: "Pro"})
        self.result("app-auto-group", "--name=Pro")
        self.assertEqual(sources.group(), "Pro")

    def list_models(self, email: str, *ids: str) -> None:
        catalog = ModelCatalog.load(self.env.models_cache)
        catalog.record(email, [Model(model_id, model_id) for model_id in ids], 1.0)
        catalog.save()

    def test_a_candidate_must_offer_every_model_of_the_account_in_use(self) -> None:
        self.list_models(A, "pro-only", "shared")
        self.list_models(B, "shared")
        self.list_models(C, "shared", "pro-only", "extra")
        sources = cli_app._sources(self.env)
        self.assertFalse(sources.covers(B, A))
        self.assertTrue(sources.covers(C, A))
        self.assertTrue(sources.covers(A, B))

    def test_models_that_are_not_known_yet_never_block_a_switch(self) -> None:
        self.list_models(A, "pro-only")
        sources = cli_app._sources(self.env)
        self.assertTrue(sources.covers(B, A))
        self.assertTrue(sources.covers(A, B))


if __name__ == "__main__":
    unittest.main()
