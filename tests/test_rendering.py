"""default_rendering: full screen, unless the user's settings already hold a rendering mode."""

from __future__ import annotations

import json
import unittest

from agylib.rendering import default_rendering
from tests.tmpdir import TempDirTestCase

FULL_SCREEN = {"altScreenMode": "always"}


class DefaultRenderingTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user = self.tmp / "settings.json"

    def test_without_settings_of_the_user_a_run_is_full_screen(self) -> None:
        self.assertEqual(default_rendering(None), FULL_SCREEN)
        self.assertEqual(default_rendering(self.user), FULL_SCREEN)

    def test_settings_without_a_mode_leave_the_run_full_screen(self) -> None:
        self.user.write_text(json.dumps({"colorScheme": "dark", "trustedWorkspaces": []}), "utf-8")
        self.assertEqual(default_rendering(self.user), FULL_SCREEN)

    def test_every_mode_the_user_holds_is_kept(self) -> None:
        for mode in ("always", "never", "default", "", None):
            self.user.write_text(json.dumps({"altScreenMode": mode}), encoding="utf-8")
            self.assertEqual(default_rendering(self.user), {}, mode)

    def test_a_file_saved_with_a_byte_order_mark_is_read(self) -> None:
        self.user.write_text(json.dumps({"altScreenMode": "never"}), encoding="utf-8-sig")
        self.assertEqual(default_rendering(self.user), {})
        self.user.write_text(json.dumps({"colorScheme": "dark"}), encoding="utf-8-sig")
        self.assertEqual(default_rendering(self.user), FULL_SCREEN)

    def test_a_file_that_is_no_settings_object_holds_no_mode(self) -> None:
        for text in ("{not json", "[]", '"altScreenMode"', "null", ""):
            self.user.write_text(text, encoding="utf-8")
            self.assertEqual(default_rendering(self.user), FULL_SCREEN, text)


if __name__ == "__main__":
    unittest.main()
