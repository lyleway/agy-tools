"""`agy-core migrate`: the preview, the migration, its undoing, and what is said about each."""

from __future__ import annotations

import json
from dataclasses import replace
from unittest import mock

from tests.migration import MigrationTest, RefusingKeychain


class MigrateCommandTest(MigrationTest):
    def ok(self, *argv: str) -> str:
        code, out, err = self.run_command("migrate", *argv)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def failed(self, *argv: str) -> tuple[str, str]:
        code, out, err = self.run_command("migrate", *argv)
        self.assertEqual(code, 1, out)
        return out, err

    def as_json(self, *argv: str) -> dict[str, object]:
        data: dict[str, object] = json.loads(self.ok("--json", *argv))
        return data


class PreviewTest(MigrateCommandTest):
    def test_the_preview_says_what_would_happen_and_changes_nothing(self) -> None:
        self.install_agy_bar("vault")
        before = self.machine()
        out = self.ok()
        self.assertIn("这只是预览，什么都还没有改动", out)
        for line in (
            "账号（6 个）",
            "alice@gmail.com",
            "agy-core migrate --apply",
            "--accounts-only",
        ):
            self.assertIn(line, out)
        self.assertEqual(self.machine(), before)
        self.assertFalse(self.env.migrations_dir.exists())

    def test_nothing_is_said_about_logins_and_keychain_accounts_are_left_unread(self) -> None:
        self.install_agy_bar("vault")
        out = self.ok()
        self.assertNotIn("fake-refresh", out)
        self.assertIn("钥匙串", out)

    def test_a_machine_without_agy_bar_is_told_there_is_nothing_to_do(self) -> None:
        self.assertIn("没有找到 agy-bar", self.ok())
        self.assertIn("没有找到 agy-bar", self.ok("--apply"))
        self.assertFalse(self.env.migrations_dir.exists())

    def test_a_preview_that_cannot_be_carried_out_says_why_instead_of_how(self) -> None:
        self.install_agy_bar("vault")
        self.env.hooks_file.write_text("{broken", encoding="utf-8")
        out = self.ok()
        self.assertIn("读取不了", out)
        self.assertNotIn("确认无误后运行", out)

    def test_the_users_own_agy_command_is_left_and_the_way_to_use_agy_manager_is_told(self) -> None:
        self.install_agy_bar("custom-agy")
        out = self.ok()
        self.assertIn("你自己设置了 agy 命令", out)
        self.assertIn("换成 agy-auto", out)
        self.assertEqual(self.as_json()["custom_agy"], True)

    def test_taking_over_is_left_out_when_only_the_accounts_are_asked_for(self) -> None:
        self.install_agy_bar("vault")
        out = self.ok("--accounts-only")
        self.assertNotIn("拿掉 agy-bar 的接入", out)
        self.assertNotIn("/stats", out)


class ApplyTest(MigrateCommandTest):
    def test_applying_migrates_and_says_how_to_undo(self) -> None:
        self.install_agy_bar("vault")
        out = self.ok("--apply")
        self.assertIn("迁移完成", out)
        self.assertIn("agy-core migrate --rollback", out)
        self.assertNotIn("这只是预览", out)
        self.assertIn("alice@gmail.com", self.env.accounts_file.read_text(encoding="utf-8"))

    def test_the_group_asked_for_is_the_one_the_accounts_join(self) -> None:
        self.install_agy_bar("vault")
        self.ok("--apply", "--group=工作")
        groups = json.loads(self.env.rotation_groups_file.read_text(encoding="utf-8"))
        self.assertEqual(groups["alice@gmail.com"], "工作")

    def test_only_the_accounts_come_over_when_asked(self) -> None:
        self.install_agy_bar("vault")
        self.ok("--apply", "--accounts-only")
        self.assertIn("agy-bar-tui", self.env.hooks_file.read_text(encoding="utf-8"))
        self.assertIn("alice@gmail.com", self.env.accounts_file.read_text(encoding="utf-8"))

    def test_a_group_name_nobody_can_use_is_refused_before_anything_is_done(self) -> None:
        self.install_agy_bar("vault")
        before = self.machine()
        _, err = self.failed("--apply", f"--group={'长' * 25}")
        self.assertIn("分组名", err)
        self.assertEqual(self.machine(), before)

    def test_a_blank_group_name_means_the_group_agy_bar_had_in_mind(self) -> None:
        self.install_agy_bar("vault")
        self.ok("--apply", "--group=   ")
        groups = json.loads(self.env.rotation_groups_file.read_text(encoding="utf-8"))
        self.assertEqual(groups["alice@gmail.com"], "默认")


class JsonTest(MigrateCommandTest):
    def test_a_preview_for_the_app(self) -> None:
        self.install_agy_bar("vault")
        data = self.as_json()
        self.assertEqual((data["found"], data["applied"], data["record"]), (True, False, ""))
        self.assertEqual(data["group"], "默认")
        self.assertEqual(
            data["proxy"],
            {"mode": "manual", "url": "http://127.0.0.1:7890", "bypass": [".corp.example"]},
        )
        accounts = data["accounts"]
        assert isinstance(accounts, list)
        self.assertEqual(
            [(item["name"], item["action"]) for item in accounts[:3]],
            [("alice", "add"), ("lab", "add"), ("ghost", "skip")],
        )

    def test_the_migration_for_the_app_names_the_record_that_undoes_it(self) -> None:
        self.install_agy_bar("vault")
        data = self.as_json("--apply")
        self.assertEqual(data["applied"], True)
        self.assertTrue((self.env.migrations_dir / str(data["record"])).is_dir())

    def test_the_app_is_told_which_migration_can_be_undone(self) -> None:
        self.install_agy_bar("vault")
        self.assertEqual(self.as_json()["undoable"], "")
        record = str(self.as_json("--apply")["record"])
        self.assertEqual(self.as_json()["undoable"], record)
        self.ok("--rollback")
        self.assertEqual(self.as_json()["undoable"], "")

    def test_no_login_is_ever_in_the_json(self) -> None:
        self.install_agy_bar("vault")
        for argv in ((), ("--apply",)):
            with self.subTest(argv):
                self.assertNotIn("fake-", self.ok("--json", *argv))

    def test_what_agy_bar_holds_is_summed_up_for_the_app(self) -> None:
        self.install_agy_bar("plain")
        data = self.as_json()
        self.assertEqual(
            data["agy_bar"],
            {
                "status_bar": True,
                "session_commands": True,
                "command": True,
                "program": True,
                "terminal": True,
            },
        )


class FailureTest(MigrateCommandTest):
    def test_a_refusing_keychain_is_an_error_and_nothing_was_changed(self) -> None:
        self.install_agy_bar("vault")
        self.env = replace(self.env, agy_bar_keychain=RefusingKeychain())
        before = self.machine()
        out, err = self.failed("--apply")
        self.assertEqual(out, "")
        self.assertIn("钥匙串", err)
        self.assertNotIn("rollback", err)
        self.assertEqual(self.machine(), before)

    def test_the_app_is_told_whether_there_is_anything_to_undo(self) -> None:
        self.install_agy_bar("vault")
        self.env = replace(self.env, agy_bar_keychain=RefusingKeychain())
        out, err = self.failed("--json", "--apply")
        self.assertEqual(err, "")
        self.assertEqual(json.loads(out)["undoable"], False)
        self.assertIn("钥匙串", json.loads(out)["error"])

    def test_a_failure_part_way_says_how_to_undo_what_was_done(self) -> None:
        self.install_agy_bar("plain")
        with mock.patch("agylib.migrate_apply.install", side_effect=OSError("boom")):
            out, err = self.failed("--apply")
        self.assertIn("没有做完", err)
        self.assertIn("agy-core migrate --rollback", err)
        self.assertNotIn("boom", err)
        self.assertEqual(out, "")

    def test_the_app_is_told_the_failure_can_be_undone(self) -> None:
        self.install_agy_bar("plain")
        with mock.patch("agylib.migrate_apply.install", side_effect=OSError("boom")):
            out, _ = self.failed("--json", "--apply")
        self.assertEqual(json.loads(out)["undoable"], True)

    def test_only_macos_is_supported(self) -> None:
        self.env = replace(self.env, terminal=replace(self.env.terminal, darwin=False))
        _, err = self.failed()
        self.assertIn("macOS", err)
        out, _ = self.failed("--json")
        self.assertIn("macOS", json.loads(out)["error"])

    def test_the_reason_is_in_the_journal_not_on_the_screen(self) -> None:
        self.install_agy_bar("plain")
        with mock.patch("agylib.migrate_apply.install", side_effect=OSError("boom 28")):
            self.failed("--apply")
        self.assertIn("boom 28", self.env.journal_file.read_text(encoding="utf-8"))


class RollbackTest(MigrateCommandTest):
    def test_the_latest_migration_is_undone(self) -> None:
        self.install_agy_bar("vault")
        before = self.machine()
        self.ok("--apply")
        out = self.ok("--rollback")
        self.assertIn("已撤销", out)
        self.assertIn("移除了 5 个导入的账号", out)
        self.assertEqual(self.machine(), before)

    def test_a_migration_can_be_undone_by_its_name(self) -> None:
        self.install_agy_bar("vault")
        record = str(self.as_json("--apply")["record"])
        data: dict[str, object] = json.loads(self.ok("--json", "--rollback", record))
        self.assertEqual(data["logins_removed"], 5)
        self.assertGreater(int(str(data["restored"])), 10)

    def test_what_was_changed_since_is_listed_and_left(self) -> None:
        self.install_agy_bar("customized")
        self.ok("--apply")
        rc = self.home / ".zshrc"
        rc.write_text(rc.read_text(encoding="utf-8") + "export LATER=1\n", encoding="utf-8")
        out = self.ok("--rollback")
        self.assertIn("没有动", out)
        self.assertIn(".zshrc", out)

    def test_nothing_to_undo_is_an_error(self) -> None:
        _, err = self.failed("--rollback")
        self.assertIn("没有可以撤销", err)

    def test_the_same_migration_is_undone_once(self) -> None:
        self.install_agy_bar("vault")
        self.ok("--apply")
        self.ok("--rollback")
        _, err = self.failed("--rollback")
        self.assertIn("没有可以撤销", err)

    def test_undoing_and_migrating_are_not_asked_together(self) -> None:
        _, err = self.failed("--rollback", "--apply")
        self.assertIn("不能和", err)
