"""`/doctor`: each thing worth checking is one line, marked fine, worth a look, or wrong."""

from __future__ import annotations

import json
import unittest
from contextlib import ExitStack
from dataclasses import replace

from agylib import display_switch, hooks, skills
from agylib.accounts import BACKUP_SERVICE
from agylib.inline_actions import Session
from agylib.inline_doctor import Health, collect_health, report
from tests.inline_env import A, B, C, InlineTestCase
from tests.support import hook_answering_commands, hook_scripts_current
from tests.test_inline_view import plain

HEALTHY = Health(hook_problem=None, hud_on=True, title_on=True, proxy="")


class ReportTest(InlineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.supervised = Session(
            "conv-1", "gemini-3.8-flash-high", A, self.tmp / "e", one_shot=False
        )

    def lines(self, session: Session | None = None, health: Health = HEALTHY) -> list[str]:
        return plain(report(session or self.supervised, self.roster(), health)).splitlines()

    def test_everything_in_order_is_one_line_each_without_a_complaint(self) -> None:
        heading, supervision, hook, accounts, rotation, proxy, displays = self.lines()
        self.assertIn("检查", heading)
        self.assertEqual(supervision, "✓ 这个会话受 agy管家 监管：账号 a@x.com，分组「Pro」")
        self.assertEqual(hook, "✓ agy 钩子和会话命令都已装好")
        self.assertEqual(accounts, "✓ 3 个账号，登录都在")
        self.assertEqual(rotation, "✓ 有可以互相换号的分组")
        self.assertEqual(proxy, "· 这个会话没有走代理")
        self.assertEqual(displays, "· 状态栏 HUD 已开启，标签页标题 已开启")

    def test_agy_bar_still_wired_in_is_a_warning_that_says_what_to_do(self) -> None:
        lines = self.lines(health=replace(HEALTHY, agy_bar=True))
        self.assertEqual(len(lines), 8)
        self.assertTrue(lines[3].startswith("! agy-bar 还接在 agy 里"))
        self.assertIn("agy-core migrate", lines[3])

    def test_a_session_nobody_supervises_is_the_one_thing_marked_wrong(self) -> None:
        lines = self.lines(replace(self.supervised, events_file=None))
        self.assertTrue(lines[1].startswith("✗ 这个会话没有受 agy管家 监管"))
        self.assertIn("agy --conversation=conv-1", lines[1])
        self.assertEqual([line[0] for line in lines[2:5]], ["✓", "✓", "✓"])

    def test_a_one_shot_session_is_a_note_not_a_fault(self) -> None:
        lines = self.lines(replace(self.supervised, events_file=None, one_shot=True))
        self.assertEqual(lines[1], "· 这个会话是一次性运行的，不会换号")

    def test_an_account_outside_every_group_is_a_warning(self) -> None:
        self.put_groups({B: "Pro", C: "Pro"})
        self.assertTrue(self.lines()[1].startswith("! 这个会话受 agy管家 监管，但当前账号没有加入"))

    def test_an_unknown_account_of_the_session_is_a_warning_too(self) -> None:
        lines = self.lines(replace(self.supervised, account=""))
        self.assertTrue(lines[1].startswith("! "))

    def test_a_hook_that_does_not_work_is_wrong_and_says_why(self) -> None:
        lines = self.lines(health=replace(HEALTHY, hook_problem="钩子脚本不存在"))
        self.assertEqual(lines[2], "✗ 钩子脚本不存在")

    def test_accounts_without_a_login_are_named(self) -> None:
        self.keychain.delete(BACKUP_SERVICE, B)
        self.keychain.delete(BACKUP_SERVICE, C)
        self.assertEqual(self.lines()[3], "! 3 个账号，其中没有保存登录的：b@x.com、c@x.com")

    def test_no_accounts_at_all_is_a_warning(self) -> None:
        self.accounts_file.write_text("", encoding="utf-8")
        self.assertEqual(self.lines()[3], "! 还没有添加账号")

    def test_without_a_group_of_two_there_is_nothing_to_switch_between(self) -> None:
        self.put_groups({A: "One", B: "Two", C: "Three"})
        self.assertTrue(self.lines()[4].startswith("! 没有哪个分组里有两个以上账号"))

    def test_the_proxy_and_the_displays_are_reported_as_they_are(self) -> None:
        health = Health(None, hud_on=False, title_on=True, proxy="http://127.0.0.1:7890")
        lines = self.lines(health=health)
        self.assertEqual(lines[5], "· 这个会话走代理 http://127.0.0.1:7890")
        self.assertEqual(lines[6], "· 状态栏 HUD 已关闭，标签页标题 已开启")
        self.assertEqual(self.lines()[6], "· 状态栏 HUD 已开启，标签页标题 已开启")


class CollectHealthTest(InlineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.hooks_file = self.tmp / "hooks.json"
        self.hook_bin = self.tmp / "agy-auto-hook"
        self.hud_file = self.tmp / "hud.json"
        self.title_file = self.tmp / "title.json"
        self.skills_dir = self.tmp / "skills"
        scripts = ExitStack()
        self.addCleanup(scripts.close)
        scripts.enter_context(hook_scripts_current(True))

    def collect(self, environ: dict[str, str] | None = None) -> Health:
        return collect_health(
            environ or {},
            self.hud_file,
            self.title_file,
            self.hooks_file,
            self.hook_bin,
            self.skills_dir,
        )

    def install_hook_entry(self) -> None:
        self.hooks_file.write_text(json.dumps({hooks.HOOK_NAME: hooks.hook_entry()}))
        self.hook_bin.write_text("#!/bin/sh\n", encoding="utf-8")

    def test_a_hook_that_was_never_installed_is_a_problem(self) -> None:
        self.assertIn("未安装", self.collect().hook_problem or "")

    def test_an_installed_hook_with_its_script_and_skills_is_no_problem(self) -> None:
        self.install_hook_entry()
        skills.install(self.skills_dir)
        with hook_answering_commands(True):
            self.assertIsNone(self.collect().hook_problem)

    def test_commands_that_cannot_be_typed_yet_are_a_problem_too(self) -> None:
        self.install_hook_entry()
        with hook_answering_commands(True):
            self.assertIn("/swap", self.collect().hook_problem or "")

    def test_scripts_that_are_not_the_bundled_ones_are_a_problem(self) -> None:
        self.install_hook_entry()
        with hook_scripts_current(False):
            self.assertIn("脚本已过期", self.collect().hook_problem or "")

    def test_a_hook_without_its_script_is_a_problem(self) -> None:
        self.hooks_file.write_text(json.dumps({hooks.HOOK_NAME: hooks.hook_entry()}))
        self.assertIn("不存在", self.collect().hook_problem or "")

    def test_agy_bar_still_in_the_hooks_file_is_noticed(self) -> None:
        self.assertFalse(self.collect().agy_bar)
        self.hooks_file.write_text(
            json.dumps({"agy-bar-tui": {"PreInvocation": [{"command": "node /x/tui-hook.mjs"}]}}),
            encoding="utf-8",
        )
        self.assertTrue(self.collect().agy_bar)

    def test_a_hook_of_the_users_that_is_not_agy_bars_is_not_mistaken_for_it(self) -> None:
        self.hooks_file.write_text(json.dumps({"mine": {"Stop": []}}), encoding="utf-8")
        self.assertFalse(self.collect().agy_bar)
        self.hooks_file.write_text("{broken", encoding="utf-8")
        self.assertFalse(self.collect().agy_bar)

    def test_the_displays_are_on_unless_the_user_switched_them_off(self) -> None:
        health = self.collect()
        self.assertEqual((health.hud_on, health.title_on), (True, True))
        display_switch.set_enabled(self.hud_file, False)
        health = self.collect()
        self.assertEqual((health.hud_on, health.title_on), (False, True))
        display_switch.set_enabled(self.title_file, False)
        self.assertFalse(self.collect().title_on)

    def test_the_proxy_of_the_environment_is_shown_without_its_password(self) -> None:
        health = self.collect({"HTTPS_PROXY": "http://me:secret@127.0.0.1:7890"})
        self.assertEqual(health.proxy, "http://127.0.0.1:7890")
        self.assertEqual(self.collect().proxy, "")


if __name__ == "__main__":
    unittest.main()
