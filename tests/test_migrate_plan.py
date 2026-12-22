"""What a migration from agy-bar would do: worked out from the files, and nothing written."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace

from agylib.agy_bar_files import Layout
from agylib.migrate_plan import AccountPlan, Action, Options, Plan, build_plan
from agylib.proxy import DEFAULT_BYPASS, ProxySetting
from agylib.terminal_setup import COMMANDS
from tests.migration import MigrationTest, RefusingKeychain, tree_of

BYPASS = (".corp.example",)


def stored_login(email: str) -> str:
    return json.dumps(
        {"auth_method": "consumer", "id_token_email": email, "token": {"refresh_token": "r"}}
    )


class PlanTest(MigrationTest):
    def plan(self, *, ask: bool = False, accounts_only: bool = False, group: str = "") -> Plan:
        return build_plan(self.env, Options(accounts_only, group, ask))

    def by_name(self, plan: Plan) -> dict[str, AccountPlan]:
        return {item.name: item for item in plan.accounts}

    def edit_config(self, **settings: object) -> None:
        path = Layout(self.home).config_file
        config = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**config, **settings}), encoding="utf-8")

    def write_vault(self, slots: list[Mapping[str, object]], secrets: Mapping[str, str]) -> None:
        layout = Layout(self.home)
        layout.index_file.parent.mkdir(parents=True, exist_ok=True)
        layout.index_file.write_text(
            json.dumps({"version": 1, "accounts": slots}), encoding="utf-8"
        )
        layout.vault_file.write_text(
            json.dumps({"version": 1, "secrets": secrets}), encoding="utf-8"
        )

    def slot(self, ident: str, alias: str, weight: int = 50) -> dict[str, object]:
        return {"id": ident, "alias": alias, "weight": weight, "storageBackend": "file"}


class WhatIsThereTest(PlanTest):
    def test_a_machine_without_agy_bar_has_nothing_to_migrate(self) -> None:
        plan = self.plan()
        self.assertFalse(plan.found)
        self.assertEqual((plan.accounts, plan.notes, plan.blocked), ((), (), ""))
        self.assertFalse(plan.switch_over)

    def test_planning_writes_nothing_even_where_the_keychain_is_asked(self) -> None:
        self.install_agy_bar("vault")
        before = tree_of(self.tmp)
        self.plan(ask=True)
        self.assertEqual(tree_of(self.tmp), before)

    def test_agy_bar_taken_out_by_hand_but_its_accounts_kept_is_still_found(self) -> None:
        self.install_agy_bar("vault")
        for path in (self.home / ".local" / "bin" / "agy-bar", self.home / ".zshrc"):
            path.unlink()
        plan = self.plan()
        self.assertTrue(plan.found)
        self.assertFalse(plan.footprint.shim)

    def test_a_vault_that_cannot_be_read_is_said_so(self) -> None:
        self.install_agy_bar("plain")
        index = Layout(self.home).index_file
        index.parent.mkdir(parents=True)
        index.write_text("{broken", encoding="utf-8")
        plan = self.plan()
        self.assertEqual(plan.accounts, ())
        self.assertIn("账号库", plan.notes[0])


class AccountsTest(PlanTest):
    def test_each_account_of_the_vault_gets_its_own_fate(self) -> None:
        self.install_agy_bar("vault")
        found = self.by_name(self.plan())
        alice = found["alice"]
        self.assertEqual(
            (alice.action, alice.email, alice.alias, alice.weight, alice.group),
            (Action.ADD, "alice@gmail.com", "alice", 60, "默认"),
        )
        self.assertEqual(found["ghost"].action, Action.SKIP)
        self.assertIn("没有邮箱", found["ghost"].note)

    def test_the_default_weight_is_no_weight_at_all(self) -> None:
        self.install_agy_bar("vault")
        self.assertEqual(self.by_name(self.plan())["7"].weight, 0)

    def test_an_account_agy_bar_only_uses_by_hand_joins_no_group_and_gets_no_weight(self) -> None:
        self.install_agy_bar("vault")
        lab = self.by_name(self.plan())["lab"]
        self.assertEqual((lab.action, lab.group, lab.weight, lab.alias), (Action.ADD, "", 0, "lab"))
        self.assertIn("手动", lab.note)

    def test_an_alias_that_is_only_digits_is_dropped_and_said_so(self) -> None:
        self.install_agy_bar("vault")
        seven = self.by_name(self.plan())["7"]
        self.assertEqual((seven.action, seven.alias), (Action.ADD, ""))
        self.assertIn("「7」", seven.note)

    def test_a_preview_leaves_the_keychain_accounts_unread(self) -> None:
        self.install_agy_bar("vault")
        plan = self.plan()
        for name in ("work", "dave"):
            item = self.by_name(plan)[name]
            self.assertEqual((item.action, item.email, item.payload), (Action.PENDING, "", ""))
        self.assertEqual(self.by_name(plan)["work"].weight, 90)
        self.assertTrue(any("钥匙串" in note for note in plan.notes))

    def test_a_real_migration_reads_them(self) -> None:
        self.install_agy_bar("vault")
        found = self.by_name(self.plan(ask=True))
        self.assertEqual(
            (found["work"].action, found["work"].email), (Action.ADD, "bob@example.com")
        )
        self.assertTrue(found["dave"].payload)
        self.assertFalse(any("钥匙串里" in note for note in self.plan(ask=True).notes))

    def test_logins_never_appear_in_the_report_of_the_plan(self) -> None:
        self.install_agy_bar("vault")
        for item in self.plan(ask=True).accounts:
            self.assertNotIn("fake-refresh", json.dumps(item.to_json()))

    def test_an_account_agy_manager_has_already_is_left_exactly_as_it_is(self) -> None:
        self.install_agy_bar("vault")
        self.env.accounts_file.write_text("Bob@Example.com\n", encoding="utf-8")
        work = self.by_name(self.plan(ask=True))["work"]
        self.assertEqual((work.action, work.email), (Action.EXISTS, "Bob@Example.com"))
        self.assertEqual((work.alias, work.weight, work.group, work.payload), ("", 0, "", ""))

    def test_one_account_saved_twice_is_imported_once(self) -> None:
        self.write_vault(
            [self.slot("s1", "first"), self.slot("s2", "second")],
            {"s1": stored_login("dup@x.com"), "s2": stored_login("DUP@x.com")},
        )
        found = self.by_name(self.plan())
        self.assertEqual((found["first"].action, found["second"].action), (Action.ADD, Action.SKIP))
        self.assertIn("first", found["second"].note)

    def test_an_alias_somebody_already_has_is_not_taken_twice(self) -> None:
        self.write_vault(
            [self.slot("s1", "Work"), self.slot("s2", "work"), self.slot("s3", "free")],
            {key: stored_login(f"{key}@x.com") for key in ("s1", "s2", "s3")},
        )
        self.env.account_aliases_file.write_text(json.dumps({"a@x.com": "free"}), encoding="utf-8")
        found = self.by_name(self.plan())
        self.assertEqual(found["Work"].alias, "Work")
        self.assertEqual(found["work"].alias, "")
        self.assertIn("已经被别的账号用了", found["work"].note)
        self.assertIn("已经被别的账号用了", found["free"].note)

    def test_a_login_that_is_missing_is_skipped_with_the_reason(self) -> None:
        self.write_vault([self.slot("s1", "lost")], {})
        lost = self.by_name(self.plan())["lost"]
        self.assertEqual(lost.action, Action.SKIP)
        self.assertIn("没有找到", lost.note)


class GroupTest(PlanTest):
    def groups(self, plan: Plan) -> dict[str, str]:
        return {item.name: item.group for item in plan.accounts if item.action is Action.ADD}

    def test_automatic_switching_in_agy_bar_means_a_group_for_the_accounts_that_take_part(
        self,
    ) -> None:
        self.install_agy_bar("vault")
        plan = self.plan()
        self.assertEqual(plan.group, "默认")
        self.assertEqual(self.groups(plan), {"alice": "默认", "lab": "", "7": "默认"})

    def test_without_it_no_group_is_made(self) -> None:
        self.install_agy_bar("vault")
        self.edit_config(autoSwitchOnLimit=False)
        plan = self.plan()
        self.assertEqual((plan.group, set(self.groups(plan).values())), ("", {""}))

    def test_a_group_asked_for_wins_and_is_spelled_cleanly(self) -> None:
        self.install_agy_bar("vault")
        self.edit_config(autoSwitchOnLimit=False)
        plan = self.plan(group="  工作 ")
        self.assertEqual((plan.group, self.groups(plan)["alice"]), ("工作", "工作"))


class SettingsTest(PlanTest):
    def test_a_manual_proxy_comes_over_with_its_own_bypass_list(self) -> None:
        self.install_agy_bar("vault")
        self.assertEqual(self.plan().proxy, ProxySetting("manual", "http://127.0.0.1:7890", BYPASS))

    def test_a_default_proxy_counts_only_where_the_shell_command_put_agy_behind_it(self) -> None:
        self.install_agy_bar("plain")
        self.assertEqual(self.plan().proxy, ProxySetting("auto", "", DEFAULT_BYPASS))
        self.install_agy_bar("custom-agy")
        (self.home / ".zshrc").write_text("", encoding="utf-8")
        self.assertIsNone(self.plan().proxy)

    def test_a_proxy_agy_manager_already_has_is_kept(self) -> None:
        self.install_agy_bar("vault")
        self.env.proxy_file.write_text(json.dumps({"mode": "off"}), encoding="utf-8")
        self.assertIsNone(self.plan().proxy)

    def test_a_proxy_turned_off_in_agy_bar_stays_off(self) -> None:
        self.install_agy_bar("custom-agy")
        self.edit_config(proxy={"mode": "off"})
        self.assertEqual(self.plan().proxy, ProxySetting("off", "", DEFAULT_BYPASS))

    def test_the_title_switched_off_in_agy_bar_is_switched_off_here_too(self) -> None:
        self.install_agy_bar("vault")
        self.assertTrue(self.plan().title_off)

    def test_a_title_setting_agy_manager_already_has_is_kept(self) -> None:
        self.install_agy_bar("vault")
        self.env.title_file.write_text(json.dumps({"enabled": True}), encoding="utf-8")
        self.assertFalse(self.plan().title_off)

    def test_a_title_left_on_in_agy_bar_changes_nothing(self) -> None:
        self.install_agy_bar("plain")
        self.assertFalse(self.plan().title_off)


class TakeOverTest(PlanTest):
    def test_agy_manager_takes_over_unless_only_the_accounts_are_wanted(self) -> None:
        self.install_agy_bar("plain")
        plan = self.plan()
        self.assertTrue(plan.switch_over)
        self.assertEqual(plan.shell_files, (self.home / ".zshrc",))
        self.assertFalse(plan.custom_agy)
        only = self.plan(accounts_only=True)
        self.assertFalse(only.switch_over)
        self.assertFalse(any("/stats" in note for note in only.notes))
        self.assertFalse(any("状态栏" in note for note in only.notes))

    def test_the_notes_tell_what_changes_and_what_to_do(self) -> None:
        self.install_agy_bar("plain")
        notes = "\n".join(self.plan().notes)
        self.assertIn("agy管家 也有 /stats", notes)
        self.assertIn("数字会更大（agy 已清理的请求、为长对话做摘要的请求也算上了）", notes)
        self.assertIn("输出速度把思考用掉的 tokens 也算进去、读数更高", notes)
        self.assertIn("不按对话计数", notes)
        self.assertIn("没有 agy-bar 的费用、缓存倒计时、首字等待与速度、Git 增删、代理端口", notes)
        self.assertNotIn("暂时没有", notes)
        self.assertIn("重开", notes)
        self.assertIn("原样保留", notes)

    def test_the_users_own_agy_command_is_left_and_the_files_to_change_are_the_others(self) -> None:
        self.install_agy_bar("custom-agy")
        plan = self.plan()
        self.assertEqual(plan.shell_files, ())
        self.assertTrue(plan.custom_agy)
        self.assertTrue(any("你自己设置了 agy 命令" in note for note in plan.notes))
        self.assertFalse(self.plan(accounts_only=True).custom_agy)

    def test_an_own_agy_command_that_already_runs_agy_auto_is_not_called_a_custom_agy(
        self,
    ) -> None:
        self.install_agy_bar("custom-agy")
        (self.home / ".zshrc").write_text("alias agy=agy-auto\n", encoding="utf-8")
        plan = self.plan()
        self.assertEqual(plan.shell_files, ())
        self.assertFalse(plan.custom_agy)
        self.assertFalse(any("你自己设置了 agy 命令" in note for note in plan.notes))

    def test_the_shell_file_the_function_goes_into_is_listed_with_the_one_with_agy_bars_block(
        self,
    ) -> None:
        self.install_agy_bar("customized")
        self.assertEqual(self.plan().shell_files, (self.home / ".zshrc",))


class BlockedTest(PlanTest):
    def test_a_keychain_that_refuses_blocks_the_migration_before_anything_is_done(self) -> None:
        self.install_agy_bar("vault")
        self.env = replace(self.env, agy_bar_keychain=RefusingKeychain())
        plan = self.plan(ask=True)
        self.assertIn("钥匙串", plan.blocked)
        self.assertEqual(self.plan(ask=False).blocked, "")

    def test_a_hooks_file_that_cannot_be_edited_blocks_taking_over_but_not_the_accounts(
        self,
    ) -> None:
        self.install_agy_bar("vault")
        self.env.hooks_file.write_text("{broken", encoding="utf-8")
        self.assertIn("读取不了", self.plan().blocked)
        self.assertEqual(self.plan(accounts_only=True).blocked, "")

    def test_commands_that_are_missing_block_taking_over(self) -> None:
        self.install_agy_bar("plain")
        (self.env.terminal.source_dir / COMMANDS[0]).unlink()
        self.assertIn("找不到", self.plan().blocked)
