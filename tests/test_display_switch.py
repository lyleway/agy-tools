"""The switches that keep the HUD or the terminal title out of a session when not wanted."""

from __future__ import annotations

import unittest

from agylib.display_switch import is_enabled, set_enabled
from agylib.errors import UserFacingError
from tests.tmpdir import TempDirTestCase


class DisplaySwitchTest(TempDirTestCase):
    def test_a_display_is_on_until_the_user_switches_it_off(self) -> None:
        path = self.tmp / "hud.json"
        self.assertTrue(is_enabled(path))
        set_enabled(path, False)
        self.assertFalse(is_enabled(path))
        set_enabled(path, True)
        self.assertTrue(is_enabled(path))

    def test_only_a_plain_false_switches_a_display_off(self) -> None:
        path = self.tmp / "hud.json"
        for content in ("", "{not json", "[]", "{}", '{"enabled": 0}', '{"enabled": "no"}'):
            path.write_text(content, encoding="utf-8")
            self.assertTrue(is_enabled(path), content)
        path.write_text('{"enabled": false}', encoding="utf-8")
        self.assertFalse(is_enabled(path))

    def test_a_choice_that_cannot_be_saved_is_worded_for_the_user(self) -> None:
        (self.tmp / "file").write_text("", encoding="utf-8")
        with self.assertRaises(UserFacingError) as caught:
            set_enabled(self.tmp / "file" / "hud.json", False)
        self.assertIn("没能保存", str(caught.exception))
        self.assertTrue(caught.exception.detail)

    def test_a_save_leaves_no_staging_file_behind(self) -> None:
        set_enabled(self.tmp / "hud.json", False)
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["hud.json"])


if __name__ == "__main__":
    unittest.main()
