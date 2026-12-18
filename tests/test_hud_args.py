"""A session nobody supervises still gets the HUD, unless something of the user's is in the way."""

from __future__ import annotations

import json
import shlex
import sys
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from agylib.hud_setting import set_enabled
from agylib.statusline import hud_args
from tests.tmpdir import TempDirTestCase

POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the stand-in agy is a shell script")


@POSIX_ONLY
class HudArgsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.asked = self.tmp / "asked"
        self.hud_bin = self.tmp / "bin" / "agy-hud.py"
        self.hud_file = self.tmp / "hud.json"
        self.user = self.tmp / "settings.json"
        self.agy = self._agy("  --settings string  x")

    def _agy(self, help_text: str) -> Path:
        """An agy that answers every run with `help_text` and notes that it was asked."""
        path = self.tmp / "agy"
        script = f"#!/bin/sh\necho asked >> '{self.asked}'\ncat <<'EOF'\n{help_text}\nEOF\n"
        path.write_text(script, encoding="utf-8")
        path.chmod(0o755)
        return path

    def _args(self, args: list[str] | None = None, agy: Path | None = None) -> list[str]:
        return hud_args(
            agy or self.agy,
            ["-c"] if args is None else args,
            self.user,
            hud_bin=self.hud_bin,
            hud_file=self.hud_file,
        )

    def _command_words(self, args: list[str]) -> list[str]:
        settings = json.loads(args[1])
        self.assertEqual(list(settings), ["statusLine"])
        line = settings["statusLine"]
        self.assertEqual((line["type"], line["stack_with_default"]), ("command", True))
        return shlex.split(line["command"])

    def test_the_hud_goes_in_front_of_the_arguments_below_agys_own_status_line(self) -> None:
        args = self._args()
        self.assertEqual((args[0], args[2:]), ("--settings", ["-c"]))
        self.assertEqual(
            self._command_words(args), ["exec", sys.executable, "-I", "-S", str(self.hud_bin)]
        )
        self.assertTrue(self.hud_bin.is_file())

    def test_the_hud_is_told_which_indicators_agy_shows_itself(self) -> None:
        self.user.write_text(json.dumps({"usageIndicators": ["quota"]}), encoding="utf-8")
        self.assertEqual(self._command_words(self._args())[-1], "quota")

    def test_the_hud_works_with_an_agy_that_lists_the_short_flag_too(self) -> None:
        self.assertEqual(self._args(agy=self._agy("  -s, --settings string  x"))[0], "--settings")

    def test_nothing_the_user_chose_is_overridden(self) -> None:
        choices: dict[str, Callable[[], object]] = {
            "a status line of their own": lambda: self.user.write_text(
                json.dumps({"statusLine": {"command": "echo mine"}}), encoding="utf-8"
            ),
            "a status line switched off": lambda: self.user.write_text(
                json.dumps({"statusLine": {"command": "echo", "enabled": False}}), encoding="utf-8"
            ),
            "the HUD switched off": lambda: set_enabled(self.hud_file, False),
        }
        for name, choose in choices.items():
            with self.subTest(name):
                choose()
                self.assertEqual(self._args(), ["-c"])
                self.assertFalse(self.hud_bin.exists())
                # These are settled before agy is asked anything.
                self.assertFalse(self.asked.exists())
                self.user.unlink(missing_ok=True)
                self.hud_file.unlink(missing_ok=True)

    def test_settings_chosen_by_the_caller_are_left_alone(self) -> None:
        for args in (["--settings", "{}"], ["--settings={}"], ["-c", "--settings", "x"]):
            self.assertEqual(self._args(args), args)
        self.assertFalse(self.asked.exists())

    def test_an_agy_without_the_flag_or_that_cannot_be_asked_is_left_plain(self) -> None:
        for agy in (self._agy("  --model string  x"), self.tmp / "missing"):
            self.assertEqual(self._args(agy=agy), ["-c"])
        self.assertFalse(self.hud_bin.exists())

    def test_a_hud_that_cannot_be_written_leaves_the_session_plain(self) -> None:
        (self.tmp / "bin").write_text("", encoding="utf-8")
        self.assertEqual(self._args(), ["-c"])

    def test_windows_gets_none(self) -> None:
        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(self._args(), ["-c"])
        self.assertFalse(self.asked.exists())


if __name__ == "__main__":
    unittest.main()
