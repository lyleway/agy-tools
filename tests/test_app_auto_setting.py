"""The rotation group the Antigravity app switches within by itself, stored apart from the CLI's."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from agylib.app_auto_setting import load_group, store_group
from agylib.rotation_groups import GroupError
from tests.tmpdir import TempDirTestCase

GROUPS = ["Pro", "Free"]


class AppAutoSettingTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "state" / "app-auto.json"

    def test_nothing_is_chosen_to_begin_with(self) -> None:
        self.assertIsNone(load_group(self.path))

    def test_the_group_chosen_is_stored_and_read_back(self) -> None:
        self.assertEqual(store_group("Pro", GROUPS, self.path), "Pro")
        self.assertEqual(load_group(self.path), "Pro")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"group": "Pro"})

    def test_a_name_is_spelled_as_the_group_it_matches_ignoring_case_and_spacing(self) -> None:
        self.assertEqual(store_group("  fREe  ", GROUPS, self.path), "Free")

    def test_a_name_without_a_group_is_refused_and_changes_nothing(self) -> None:
        store_group("Pro", GROUPS, self.path)
        with self.assertRaises(GroupError) as unknown:
            store_group("Nope", GROUPS, self.path)
        self.assertEqual(str(unknown.exception), "没有名为「Nope」的分组")
        self.assertEqual(load_group(self.path), "Pro")

    def test_a_blank_name_clears_the_choice(self) -> None:
        store_group("Pro", GROUPS, self.path)
        self.assertIsNone(store_group("   ", GROUPS, self.path))
        self.assertIsNone(load_group(self.path))

    def test_a_file_that_cannot_be_read_means_no_choice(self) -> None:
        self.path.parent.mkdir(parents=True)
        for text in ("not json", "[]", '{"group": 3}', '{"group": ""}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertIsNone(load_group(self.path), text)

    def test_a_choice_that_cannot_be_saved_is_reported_in_plain_words(self) -> None:
        with (
            mock.patch("agylib.app_auto_setting.replace_object", side_effect=OSError("disk full")),
            self.assertRaises(GroupError) as unsaved,
        ):
            store_group("Pro", GROUPS, self.path)
        self.assertIn("没能保存设置", str(unsaved.exception))
        self.assertEqual(unsaved.exception.detail, "disk full")


if __name__ == "__main__":
    unittest.main()
