"""Carrying a migration out on a scratch machine, and undoing it: the machine is compared whole."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from unittest import mock

from agylib.agy_bar_files import Layout
from agylib.errors import UserFacingError
from agylib.migrate_apply import MigrationError, apply
from agylib.migrate_journal import Undone, undo
from agylib.migrate_plan import Options, Plan, build_plan
from agylib.terminal_setup import COMMANDS, MARKERS, TerminalError
from agylib.token_slot import parse_login
from tests.migration import MigrationTest, RefusingKeychain

NOON = datetime(2026, 12, 19, 12, 0, 0)
OURS = f"{MARKERS.start}\nagy() {{\n"


class ApplyTest(MigrationTest):
    def plan(self, *, accounts_only: bool = False, group: str = "") -> Plan:
        return build_plan(self.env, Options(accounts_only, group, ask_keychain=True))

    def migrate(self, *, accounts_only: bool = False, group: str = "") -> str:
        return apply(self.env, self.plan(accounts_only=accounts_only, group=group), NOON)

    def rollback(self) -> Undone:
        return undo(self.env.migrations_dir, None, self.env.store)

    def state(self, name: str) -> dict[str, str]:
        text = (self.tmp / name).read_text(encoding="utf-8") if (self.tmp / name).exists() else "{}"
        found: dict[str, str] = json.loads(text)
        return found

    def listed(self) -> list[str]:
        return self.env.accounts_file.read_text(encoding="utf-8").split()


class AccountsTest(ApplyTest):
    def test_the_accounts_come_over_with_their_names_weights_and_group(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        existing = ["a@x.com", "b@x.com", "c@x.com"]
        brought = [
            "alice@gmail.com",
            "carol@example.com",
            "erin@example.com",
            "bob@example.com",
            "dave@example.com",
        ]
        self.assertEqual(self.listed(), [*existing, *brought])
        self.assertEqual(
            self.state("aliases.json"),
            {
                "alice@gmail.com": "alice",
                "carol@example.com": "lab",
                "bob@example.com": "work",
                "dave@example.com": "dave",
            },
        )
        self.assertEqual(
            self.state("weights.json"),
            {"alice@gmail.com": 60, "bob@example.com": 90, "dave@example.com": 20},
        )
        groups = self.state("rotation-groups.json")
        self.assertEqual(groups["alice@gmail.com"], "默认")
        self.assertNotIn("carol@example.com", groups)

    def test_the_accounts_agy_manager_already_had_keep_the_group_they_had_been_in(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        groups = self.state("rotation-groups.json")
        self.assertEqual({groups[e] for e in ("a@x.com", "b@x.com", "c@x.com")}, {"默认"})

    def test_without_automatic_switching_in_agy_bar_the_new_accounts_join_no_group(self) -> None:
        self.install_agy_bar("vault")
        config = Layout(self.home).config_file
        data = json.loads(config.read_text(encoding="utf-8"))
        config.write_text(json.dumps({**data, "autoSwitchOnLimit": False}), encoding="utf-8")
        self.migrate()
        groups = self.state("rotation-groups.json")
        self.assertEqual(set(groups), {"a@x.com", "b@x.com", "c@x.com"})
        self.assertIn("alice@gmail.com", self.listed())

    def test_the_login_is_kept_the_way_agy_manager_reads_it(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        for email in ("alice@gmail.com", "bob@example.com", "erin@example.com"):
            raw = self.env.store.backup_raw(email)
            assert raw is not None
            self.assertEqual(parse_login(raw).email, email)

    def test_an_account_agy_manager_has_keeps_its_login_name_weight_and_group(self) -> None:
        self.install_agy_bar("vault")
        bob = "bob@example.com"
        self.env.accounts_file.write_text(f"{bob}\n", encoding="utf-8")
        self.env.store.write_backup(bob, '{"id_token_email": "bob@example.com", "mine": true}')
        mine = self.env.store.backup_raw(bob)
        self.env.account_aliases_file.write_text(json.dumps({bob: "boss"}), encoding="utf-8")
        self.env.account_weights_file.write_text(json.dumps({bob: 33}), encoding="utf-8")
        self.migrate()
        self.assertEqual(self.env.store.backup_raw(bob), mine)
        self.assertEqual(self.state("aliases.json")[bob], "boss")
        self.assertEqual(self.state("weights.json")[bob], 33)
        self.assertEqual(self.listed().count(bob), 1)

    def test_a_login_agy_manager_holds_without_listing_the_account_is_not_overwritten(self) -> None:
        self.install_agy_bar("vault")
        alice = "alice@gmail.com"
        self.env.store.write_backup(alice, '{"id_token_email": "alice@gmail.com", "mine": true}')
        mine = self.env.store.backup_raw(alice)
        self.migrate()
        self.assertEqual(self.env.store.backup_raw(alice), mine)
        self.assertIn(alice, self.listed())
        self.rollback()
        self.assertEqual(self.env.store.backup_raw(alice), mine)

    def test_an_account_that_cannot_be_imported_is_skipped_and_the_others_come_over(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        self.assertEqual(len(self.listed()), 8)
        self.assertFalse(any("ghost" in email for email in self.listed()))

    def test_asking_again_changes_nothing(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        after_first = self.machine()
        self.assertEqual(self.migrate(), "")
        self.assertEqual(self.machine(), after_first)


class SettingsTest(ApplyTest):
    def test_the_proxy_and_the_title_setting_come_over(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        self.assertEqual(
            self.state("proxy.json"),
            {"mode": "manual", "url": "http://127.0.0.1:7890", "bypass": [".corp.example"]},
        )
        self.assertEqual(self.state("title.json"), {"enabled": False})

    def test_a_setting_agy_manager_already_has_is_not_overwritten(self) -> None:
        self.install_agy_bar("vault")
        self.env.proxy_file.write_text('{"mode": "off"}', encoding="utf-8")
        self.migrate()
        self.assertEqual(self.state("proxy.json"), {"mode": "off"})


class TakeOverTest(ApplyTest):
    def test_agy_manager_is_wired_in_and_agy_bar_is_gone(self) -> None:
        self.install_agy_bar("plain")
        self.migrate()
        hooks = json.loads(self.read(".gemini/config/hooks.json"))
        self.assertEqual(list(hooks), ["agy-auto"])
        self.assertEqual(self.read(".gemini/antigravity-cli/settings.json").strip(), "{}")
        self.assertTrue(self.read(".zshrc").startswith(OURS))
        self.assertNotIn("agy-bar", self.read(".zshrc"))
        for name in COMMANDS:
            self.assertTrue((self.home / ".local" / "bin" / name).is_symlink(), name)
        self.assertFalse((self.home / ".local" / "bin" / "agy-bar").exists())
        self.assertFalse(Layout(self.home).app_dir.exists())
        self.assertFalse(Layout(self.home).previous_settings_file.exists())
        assert self.env.skills_dir is not None
        self.assertEqual(
            sorted(p.parent.name for p in self.env.skills_dir.rglob("SKILL.md")),
            ["agy-auto", "agy-auto-doctor", "agy-auto-stats", "agy-auto-swap"],
        )
        self.assertEqual(list((self.home / ".gemini" / "skills").glob("*/SKILL.md")), [])

    def test_what_the_user_set_up_themselves_stays(self) -> None:
        self.install_agy_bar("customized")
        self.migrate()
        settings = json.loads(self.read(".gemini/antigravity-cli/settings.json"))
        self.assertEqual(settings["statusLine"]["command"], "~/bin/my-status")
        self.assertEqual(settings["title"]["command"], "~/bin/my-title")
        self.assertEqual(settings["model"], "gemini-3-pro")
        self.assertEqual(
            list(json.loads(self.read(".gemini/config/hooks.json"))), ["my-logger", "agy-auto"]
        )
        self.assertTrue(self.read(".zshrc").startswith('export PATH="$HOME/bin:$PATH"\n'))
        self.assertIn("alias ll='ls -l'\n", self.read(".zshrc"))
        self.assertIn("My own stats skill.", self.read(".gemini/skills/stats/SKILL.md"))
        self.assertFalse((self.home / ".gemini" / "skills" / "swap").exists())

    def test_the_function_agy_manager_writes_is_the_only_one_left(self) -> None:
        self.install_agy_bar("customized")
        self.migrate()
        self.assertEqual(self.read(".zshrc").count("agy() {"), 1)
        self.assertEqual(self.read(".zshrc").count(MARKERS.start), 1)

    def test_the_users_own_agy_command_is_not_replaced(self) -> None:
        self.install_agy_bar("custom-agy")
        before = self.read(".zshrc")
        self.migrate()
        self.assertEqual(self.read(".zshrc"), before)
        self.assertFalse((self.home / ".local" / "bin" / "agy-bar").exists())

    def test_bash_users_get_the_function_in_their_own_file(self) -> None:
        self.use_shell("/bin/bash")
        self.install_agy_bar("bash-profile")
        self.migrate()
        self.assertIn(MARKERS.start, self.read(".bash_profile"))
        self.assertIn("export EDITOR=vim", self.read(".bash_profile"))
        self.assertNotIn("agy-bar", self.read(".bash_profile"))

    def test_agy_bars_block_in_the_home_zsh_file_goes_where_zdotdir_points_elsewhere(self) -> None:
        self.install_agy_bar("plain")
        dots = self.tmp / "dots"
        dots.mkdir()
        environ = {"SHELL": "/bin/zsh", "PATH": "/usr/bin", "ZDOTDIR": str(dots)}
        terminal = replace(self.env.terminal, environ=environ)
        self.env = replace(self.env, terminal=terminal)
        before = self.machine()
        self.migrate()
        self.assertNotIn("agy-bar", self.read(".zshrc"))
        self.assertTrue((dots / ".zshrc").read_text(encoding="utf-8").startswith(OURS))
        self.rollback()
        self.assertEqual(self.machine(), before)

    def test_a_start_up_file_that_is_a_link_into_dotfiles_is_edited_there_and_stays_a_link(
        self,
    ) -> None:
        self.install_agy_bar("customized")
        rc = self.home / ".zshrc"
        target = self.home / "dotfiles" / "zshrc"
        target.parent.mkdir()
        target.write_text(rc.read_text(encoding="utf-8"), encoding="utf-8")
        rc.unlink()
        rc.symlink_to(target)
        before = self.machine()
        self.migrate()
        self.assertTrue(rc.is_symlink())
        self.assertIn(MARKERS.start, target.read_text(encoding="utf-8"))
        self.assertNotIn("agy-bar", target.read_text(encoding="utf-8"))
        self.rollback()
        self.assertEqual(self.machine(), before)

    def test_agy_bars_own_accounts_and_settings_are_never_deleted(self) -> None:
        self.install_agy_bar("vault")
        kept = {
            path: text
            for path, text in self.machine().items()
            if path.startswith("home/.gemini/config/agy-bar/")
            and not path.startswith("home/.gemini/config/agy-bar/app")
            and not path.endswith("previous-statusline.json")
        }
        self.assertTrue(kept)
        self.migrate()
        self.assertEqual({path: self.machine()[path] for path in kept}, kept)

    def test_only_the_accounts_come_over_when_that_is_all_that_is_asked(self) -> None:
        self.install_agy_bar("vault")
        wiring = {path: text for path, text in self.machine().items() if path.startswith("home/")}
        self.migrate(accounts_only=True)
        self.assertIn("alice@gmail.com", self.listed())
        self.assertEqual({p: t for p, t in self.machine().items() if p.startswith("home/")}, wiring)
        self.assertNotIn("agy-auto", self.env.hooks_file.read_text(encoding="utf-8"))


class FailureTest(ApplyTest):
    def test_a_keychain_that_refuses_stops_everything_before_a_single_change(self) -> None:
        self.install_agy_bar("vault")
        self.env = replace(self.env, agy_bar_keychain=RefusingKeychain())
        before = self.machine()
        with self.assertRaises(UserFacingError) as caught:
            self.migrate()
        self.assertIn("钥匙串", str(caught.exception))
        self.assertEqual(self.machine(), before)
        self.assertFalse(self.env.migrations_dir.exists())

    def test_a_hooks_file_that_cannot_be_edited_stops_everything_before_a_single_change(
        self,
    ) -> None:
        self.install_agy_bar("vault")
        self.env.hooks_file.write_text("{broken", encoding="utf-8")
        before = self.machine()
        with self.assertRaises(UserFacingError):
            self.migrate()
        self.assertEqual(self.machine(), before)

    def test_a_failure_part_way_leaves_agy_bar_in_place_and_a_record_that_undoes_the_rest(
        self,
    ) -> None:
        self.install_agy_bar("vault")
        before = self.machine()
        failing = mock.patch("agylib.migrate_apply.install", side_effect=TerminalError("绕不过去"))
        with failing, self.assertRaises(MigrationError) as caught:
            self.migrate()
        self.assertTrue(caught.exception.recorded)
        self.assertIn("绕不过去", str(caught.exception))
        self.assertIn("agy-bar-tui", self.read(".gemini/config/hooks.json"))
        self.assertTrue(Layout(self.home).app_dir.is_dir())
        self.rollback()
        self.assertEqual(self.machine(), before)

    def test_a_write_error_is_reported_in_plain_words_and_the_cause_is_kept_for_the_journal(
        self,
    ) -> None:
        self.install_agy_bar("plain")
        failing = mock.patch("agylib.migrate_apply.install", side_effect=OSError("boom 28"))
        with failing, self.assertRaises(MigrationError) as caught:
            self.migrate()
        self.assertIn("没有做完", str(caught.exception))
        self.assertNotIn("boom", str(caught.exception))
        self.assertIn("boom 28", caught.exception.detail)

    def test_a_plan_that_is_blocked_is_never_started(self) -> None:
        self.install_agy_bar("vault")
        plan = self.plan()
        blocked = replace(plan, blocked="不能迁移")
        with self.assertRaises(UserFacingError) as caught:
            apply(self.env, blocked, NOON)
        self.assertEqual(str(caught.exception), "不能迁移")
        self.assertFalse(self.env.migrations_dir.exists())


class RollbackTest(ApplyTest):
    def assert_round_trip(self, scenario: str) -> None:
        self.install_agy_bar(scenario)
        before = self.machine()
        self.migrate()
        self.assertNotEqual(self.machine(), before)
        self.rollback()
        self.assertEqual(self.machine(), before)

    def test_everything_goes_back_the_way_it_was_with_accounts_and_settings(self) -> None:
        self.assert_round_trip("vault")

    def test_everything_goes_back_the_way_it_was_with_a_customized_setup(self) -> None:
        self.assert_round_trip("customized")

    def test_everything_goes_back_the_way_it_was_with_a_plain_one(self) -> None:
        self.assert_round_trip("plain")

    def test_everything_goes_back_the_way_it_was_for_a_user_with_their_own_agy_command(
        self,
    ) -> None:
        self.assert_round_trip("custom-agy")

    def test_the_logins_that_came_over_go_again(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        undone = self.rollback()
        self.assertEqual(undone.logins_removed, 5)
        self.assertIsNone(self.env.store.backup_raw("alice@gmail.com"))

    def test_what_the_user_did_after_the_migration_is_not_undone(self) -> None:
        self.install_agy_bar("customized")
        self.migrate()
        rc = self.home / ".zshrc"
        rc.write_text(rc.read_text(encoding="utf-8") + "export LATER=1\n", encoding="utf-8")
        undone = self.rollback()
        self.assertIn("export LATER=1", rc.read_text(encoding="utf-8"))
        self.assertEqual(undone.kept, (str(rc.resolve()),))
        self.assertIn("agy-bar-tui", self.read(".gemini/config/hooks.json"))

    def test_a_login_refreshed_after_the_migration_stays(self) -> None:
        self.install_agy_bar("vault")
        self.migrate()
        self.env.store.write_backup(
            "alice@gmail.com", '{"id_token_email": "alice@gmail.com", "n": 2}'
        )
        undone = self.rollback()
        self.assertEqual((undone.logins_removed, undone.logins_kept), (4, 1))
        self.assertIsNotNone(self.env.store.backup_raw("alice@gmail.com"))

    def test_the_record_holds_no_login(self) -> None:
        self.install_agy_bar("vault")
        stamp = self.migrate()
        record = self.env.migrations_dir / stamp
        everything = "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in record.rglob("*")
            if path.is_file()
        )
        self.assertNotIn("fake-refresh", everything)
        self.assertNotIn("fake-access", everything)
