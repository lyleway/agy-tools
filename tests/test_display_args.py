"""A session nobody supervises still gets the HUD and the title, unless the user's is in the way."""

from __future__ import annotations

import json
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock

from agylib import hud
from agylib.display_switch import set_enabled
from agylib.statusline import display_args
from tests.tmpdir import TempDirTestCase

POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the stand-in agy is a shell script")


@POSIX_ONLY
class DisplayArgsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.asked = self.tmp / "asked"
        self.hud_bin = self.tmp / "bin" / "agy-hud.py"
        self.hud_file = self.tmp / "hud.json"
        self.title_file = self.tmp / "title.json"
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
        return display_args(
            agy or self.agy,
            ["-c"] if args is None else args,
            self.user,
            hud_bin=self.hud_bin,
            hud_file=self.hud_file,
            title_file=self.title_file,
        )

    def _settings(self, args: list[str]) -> dict[str, dict[str, object]]:
        settings: dict[str, dict[str, object]] = json.loads(args[1])
        return settings

    def _command_words(self, args: list[str], entry: str = "statusLine") -> list[str]:
        command = self._settings(args)[entry]["command"]
        assert isinstance(command, str)
        return shlex.split(command)

    def test_the_settings_go_in_front_of_the_arguments(self) -> None:
        args = self._args()
        self.assertEqual((args[0], args[2:]), ("--settings", ["-c"]))
        self.assertEqual(list(self._settings(args)), ["statusLine", "title"])
        self.assertTrue(self.hud_bin.is_file())

    def test_the_hud_goes_below_agys_own_status_line(self) -> None:
        args = self._args()
        line = self._settings(args)["statusLine"]
        self.assertEqual((line["type"], line["stack_with_default"]), ("command", True))
        self.assertEqual(
            self._command_words(args), ["exec", sys.executable, "-I", "-S", str(self.hud_bin)]
        )

    def test_the_title_is_worded_by_the_same_program(self) -> None:
        args = self._args()
        title = self._settings(args)["title"]
        self.assertEqual((title["type"], title["enabled"]), ("command", True))
        self.assertEqual(
            self._command_words(args, "title"),
            ["exec", sys.executable, "-I", "-S", str(self.hud_bin), hud.TAB_FLAG],
        )

    def test_the_hud_is_told_which_indicators_agy_shows_itself(self) -> None:
        self.user.write_text(json.dumps({"usageIndicators": ["quota"]}), encoding="utf-8")
        self.assertEqual(self._command_words(self._args())[-1], "quota")

    def test_the_hud_works_with_an_agy_that_lists_the_short_flag_too(self) -> None:
        self.assertEqual(self._args(agy=self._agy("  -s, --settings string  x"))[0], "--settings")

    def _write_user(self, settings: dict[str, object]) -> None:
        self.user.write_text(json.dumps(settings), encoding="utf-8")

    def test_the_part_the_user_has_a_setting_for_is_left_to_it(self) -> None:
        # What stays: the title, with a status line of the user's; the HUD, with a title command.
        status_lines: list[dict[str, object]] = [
            {"command": "echo mine"},
            {"command": "echo", "enabled": False},
        ]
        for line in status_lines:
            self._write_user({"statusLine": line})
            self.assertEqual(list(self._settings(self._args())), ["title"], line)
        titles: list[dict[str, object]] = [{"command": "echo mine"}, {"enabled": False}]
        for title in titles:
            self._write_user({"title": title})
            self.assertEqual(list(self._settings(self._args())), ["statusLine"], title)

    def test_a_display_the_user_switched_off_is_left_out(self) -> None:
        set_enabled(self.hud_file, False)
        self.assertEqual(list(self._settings(self._args())), ["title"])
        set_enabled(self.title_file, False)
        self.assertEqual(self._args(), ["-c"])
        set_enabled(self.hud_file, True)
        self.assertEqual(list(self._settings(self._args())), ["statusLine"])

    def test_a_session_with_nothing_to_add_is_plain_agy_and_asks_nothing(self) -> None:
        self._write_user({"statusLine": {"command": "echo mine"}, "title": {"command": "echo"}})
        self.assertEqual(self._args(), ["-c"])
        set_enabled(self.hud_file, False)
        set_enabled(self.title_file, False)
        self._write_user({})
        self.assertEqual(self._args(), ["-c"])
        self.assertFalse(self.hud_bin.exists())
        # These are settled before agy is asked anything.
        self.assertFalse(self.asked.exists())

    def test_a_title_setting_that_is_no_object_is_not_the_users(self) -> None:
        self._write_user({"title": "echo mine"})
        self.assertEqual(list(self._settings(self._args())), ["statusLine", "title"])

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
