"""`agy-core hud`: look at, switch on and switch off the HUD of terminal sessions."""

from __future__ import annotations

import dataclasses
import unittest

from tests.core_command import CoreCommandTest


class HudCommandTest(CoreCommandTest):
    def test_the_hud_is_on_until_it_is_switched_off(self) -> None:
        self.assertEqual(self.result("hud"), {"enabled": True})
        self.assertEqual(self.result("hud", "off"), {"enabled": False})
        self.assertEqual(self.result("hud"), {"enabled": False})
        self.assertEqual(self.result("hud", "on"), {"enabled": True})

    def test_only_on_and_off_can_be_asked_for(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_command("hud", "maybe")
        self.assertEqual(caught.exception.code, 2)

    def test_a_choice_that_cannot_be_saved_is_reported(self) -> None:
        (self.tmp / "file").write_text("", encoding="utf-8")
        self.env = dataclasses.replace(self.env, hud_file=self.tmp / "file" / "hud.json")
        code, out, _ = self.run_command("hud", "off")
        self.assertEqual(code, 1)
        (payload,) = self.lines(out)
        self.assertIn("没能保存", str(payload["error"]))
        self.assertEqual(self.result("hud"), {"enabled": True})


if __name__ == "__main__":
    unittest.main()
