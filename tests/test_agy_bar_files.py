"""agy-bar's files as the migration reads them: its settings and the accounts in its vault."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from agylib.agy_bar_files import (
    Config,
    Layout,
    Slot,
    parse_object,
    read_config,
    read_object_file,
    read_slots,
)
from tests.agy_bar_fixture import MACOS_ONLY, unpack
from tests.tmpdir import TempDirTestCase


@MACOS_ONLY
class LayoutTestCase(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.layout = Layout(self.tmp)

    def write(self, path: Path, content: str | Mapping[str, object]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            content if isinstance(content, str) else json.dumps(content), encoding="utf-8"
        )


class LayoutTest(LayoutTestCase):
    def test_every_file_is_where_agy_bar_puts_it(self) -> None:
        config = self.tmp / ".gemini" / "config" / "agy-bar"
        self.assertEqual(self.layout.config_file, config / "config.json")
        self.assertEqual(self.layout.app_dir, config / "app")
        self.assertEqual(self.layout.index_file, config / "accounts" / "index.json")
        self.assertEqual(self.layout.vault_file, config / "accounts" / "vault.json")
        self.assertEqual(self.layout.previous_settings_file, config / "previous-statusline.json")
        self.assertEqual(self.layout.hooks_file, self.tmp / ".gemini" / "config" / "hooks.json")
        self.assertEqual(self.layout.shim, self.tmp / ".local" / "bin" / "agy-bar")
        self.assertEqual(
            self.layout.skill_file("swap"), self.tmp / ".gemini" / "skills" / "swap" / "SKILL.md"
        )

    def test_the_files_agy_bar_made_are_found_where_they_were_made(self) -> None:
        unpack("vault", self.tmp)
        for path in (
            self.layout.config_file,
            self.layout.index_file,
            self.layout.vault_file,
            self.layout.previous_settings_file,
            self.layout.hooks_file,
            self.layout.settings_file,
            self.layout.shim,
            self.layout.skill_file("agy-bar"),
        ):
            self.assertTrue(path.is_file(), path)
        self.assertTrue(self.layout.app_dir.is_dir())


class JsonObjectTest(LayoutTestCase):
    def test_a_byte_order_mark_is_no_obstacle(self) -> None:
        self.assertEqual(parse_object('\ufeff{"a": 1}'), {"a": 1})

    def test_anything_but_an_object_is_none(self) -> None:
        for text in ("", "[1]", "3", "null", "{broken", '"text"'):
            with self.subTest(text):
                self.assertIsNone(parse_object(text))

    def test_a_missing_or_unreadable_file_is_none(self) -> None:
        self.assertIsNone(read_object_file(self.tmp / "absent.json"))
        binary = self.tmp / "binary.json"
        binary.write_bytes(b"\xff\xfe\x00")
        self.assertIsNone(read_object_file(binary))


class ConfigTest(LayoutTestCase):
    def config(self, content: str | Mapping[str, object]) -> Config:
        self.write(self.layout.config_file, content)
        return read_config(self.layout)

    def test_no_file_means_agy_bars_own_defaults(self) -> None:
        self.assertEqual(read_config(self.layout), Config())
        self.assertEqual(Config(), Config("auto", "", (), tab_title=True, auto_switch=False))

    def test_the_proxy_the_title_and_automatic_switching_are_read(self) -> None:
        found = self.config(
            {
                "proxy": {"mode": "manual", "url": "http://p:1", "bypass": ["a.b", 7, "c.d"]},
                "tabTitle": False,
                "autoSwitchOnLimit": True,
            }
        )
        self.assertEqual(
            found, Config("manual", "http://p:1", ("a.b", "c.d"), tab_title=False, auto_switch=True)
        )

    def test_either_name_of_the_automatic_switch_counts(self) -> None:
        self.assertTrue(self.config({"autoHandoff": True}).auto_switch)
        self.assertFalse(self.config({"autoHandoff": "yes", "autoSwitchOnLimit": 1}).auto_switch)

    def test_a_setting_that_makes_no_sense_is_the_default(self) -> None:
        found = self.config({"proxy": {"mode": "tun", "url": 3, "bypass": "x"}, "tabTitle": "no"})
        self.assertEqual(found, Config())
        self.assertEqual(self.config({"proxy": "off"}), Config())

    def test_a_file_that_is_no_json_means_the_defaults(self) -> None:
        self.assertEqual(self.config("{oops"), Config())


class SlotsTest(LayoutTestCase):
    def slots(self, accounts: object, version: object = 1) -> tuple[tuple[Slot, ...], int, str]:
        self.write(self.layout.index_file, {"version": version, "accounts": accounts})
        found = read_slots(self.layout)
        return found.items, found.unreadable, found.problem

    def test_an_installation_that_never_saved_an_account_has_none(self) -> None:
        found = read_slots(self.layout)
        self.assertEqual((found.items, found.unreadable, found.problem), ((), 0, ""))

    def test_the_accounts_the_real_vault_holds_are_all_read(self) -> None:
        unpack("vault", self.tmp)
        found = read_slots(self.layout)
        self.assertEqual(found.problem, "")
        self.assertEqual(
            [(slot.alias, slot.weight, slot.storage) for slot in found.items],
            [
                ("alice", 60, "file"),
                ("lab", 0, "file"),
                ("ghost", 50, "file"),
                ("7", 50, "file"),
                ("work", 90, "keychain"),
                ("dave", 20, "keychain"),
            ],
        )
        self.assertEqual(found.items[0].masked_email, "al***@gmail.com")
        self.assertEqual(found.items[2].masked_email, "")

    def test_a_record_that_cannot_be_read_is_counted_and_the_rest_still_read(self) -> None:
        items, unreadable, problem = self.slots(
            ["text", {"id": 7, "alias": "x"}, {"id": "", "alias": "x"}, {"id": "a", "alias": "b"}]
        )
        self.assertEqual([(slot.id, slot.alias) for slot in items], [("a", "b")])
        self.assertEqual((unreadable, problem), (3, ""))

    def test_a_weight_outside_zero_to_one_hundred_is_the_default(self) -> None:
        items, _, _ = self.slots(
            [
                {"id": f"s{n}", "alias": "", "weight": weight}
                for n, weight in enumerate((101, -1, True, "70", None, 100, 0))
            ]
        )
        self.assertEqual([slot.weight for slot in items], [50, 50, 50, 50, 50, 100, 0])

    def test_a_vault_of_another_version_or_shape_is_reported_and_not_guessed_at(self) -> None:
        for accounts, version in (([], 2), ("x", 1), (None, 1)):
            with self.subTest(version=version, accounts=accounts):
                items, _, problem = self.slots(accounts, version)
                self.assertEqual(items, ())
                self.assertIn("账号库", problem)
        self.write(self.layout.index_file, "{broken")
        self.assertIn("账号库", read_slots(self.layout).problem)
