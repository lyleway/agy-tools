"""`agy-core hud` and `agy-core title`: look at, switch on and switch off what sessions add."""

from __future__ import annotations

import dataclasses
import unittest
from collections.abc import Callable
from pathlib import Path

from agylib.cli_env import Environment
from tests.core_command import CoreCommandTest

# Each command, with the environment whose switch file is the one given.
DISPLAYS: tuple[tuple[str, Callable[[Environment, Path], Environment]], ...] = (
    ("hud", lambda env, path: dataclasses.replace(env, hud_file=path)),
    ("title", lambda env, path: dataclasses.replace(env, title_file=path)),
)


class DisplayCommandTest(CoreCommandTest):
    def test_a_display_is_on_until_it_is_switched_off(self) -> None:
        for command, _ in DISPLAYS:
            with self.subTest(command):
                self.assertEqual(self.result(command), {"enabled": True})
                self.assertEqual(self.result(command, "off"), {"enabled": False})
                self.assertEqual(self.result(command), {"enabled": False})
                self.assertEqual(self.result(command, "on"), {"enabled": True})

    def test_each_display_has_a_switch_of_its_own(self) -> None:
        self.result("hud", "off")
        self.assertEqual(self.result("title"), {"enabled": True})
        self.result("title", "off")
        self.assertEqual(self.result("hud"), {"enabled": False})
        self.result("hud", "on")
        self.assertEqual(self.result("title"), {"enabled": False})

    def test_only_on_and_off_can_be_asked_for(self) -> None:
        for command, _ in DISPLAYS:
            with self.subTest(command), self.assertRaises(SystemExit) as caught:
                self.run_command(command, "maybe")
            self.assertEqual(caught.exception.code, 2)

    def test_a_choice_that_cannot_be_saved_is_reported(self) -> None:
        (self.tmp / "file").write_text("", encoding="utf-8")
        for command, unsaveable in DISPLAYS:
            with self.subTest(command):
                self.env = unsaveable(self.env, self.tmp / "file" / "x.json")
                code, out, _ = self.run_command(command, "off")
                self.assertEqual(code, 1)
                (payload,) = self.lines(out)
                self.assertIn("没能保存", str(payload["error"]))
                self.assertEqual(self.result(command), {"enabled": True})


if __name__ == "__main__":
    unittest.main()
