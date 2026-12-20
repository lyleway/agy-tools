"""`agy-core terminal`: the terminal commands, shown, set up and taken away."""

from __future__ import annotations

import dataclasses
import sys
import unittest

from agylib.shell_rc import read_rc
from agylib.terminal_setup import COMMANDS
from tests.core_command import CoreCommandTest

# Windows has no such setup, and a link needs a privilege there.
POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the commands are linked")
WINDOWS_ONLY = unittest.skipUnless(sys.platform == "win32", "only Windows has no such setup")


class TerminalCommandTest(CoreCommandTest):
    @POSIX_ONLY
    def test_the_status_is_the_default_and_changes_nothing(self) -> None:
        found = self.result("terminal")
        self.assertEqual(found["supported"], True)
        self.assertEqual(found["commands"], dict.fromkeys(COMMANDS, "missing"))
        self.assertEqual(found["agy"], "plain")
        self.assertEqual(self.result("terminal", "status"), found)
        self.assertFalse(self.env.terminal.command_dir.exists())

    @POSIX_ONLY
    def test_installing_reports_what_it_did_and_uninstalling_takes_it_back(self) -> None:
        installed = self.result("terminal", "install")
        self.assertEqual(installed["commands"], dict.fromkeys(COMMANDS, "linked"))
        self.assertEqual(installed["agy"], "wrapped")
        self.assertEqual(installed["rc_file"], str(self.env.terminal.home / ".zshrc"))
        self.assertEqual(self.result("terminal"), installed)
        removed = self.result("terminal", "uninstall")
        self.assertEqual(removed["commands"], dict.fromkeys(COMMANDS, "missing"))
        self.assertEqual(removed["agy"], "plain")

    @POSIX_ONLY
    def test_a_setup_that_cannot_be_done_is_an_error_in_plain_words(self) -> None:
        (self.env.terminal.source_dir / "agy-auto").unlink()
        code, out, _ = self.run_command("terminal", "install")
        self.assertEqual(code, 1)
        self.assertIn("找不到", str(self.lines(out)[0]["error"]))
        self.assertEqual(read_rc(self.env.terminal.home / ".zshrc"), "")

    def test_where_there_is_no_such_thing_only_that_is_said(self) -> None:
        unsupported = dataclasses.replace(self.env.terminal, supported=False)
        self.env = dataclasses.replace(self.env, terminal=unsupported)
        self.assertEqual(self.result("terminal"), {"supported": False})
        code, out, _ = self.run_command("terminal", "install")
        self.assertEqual(code, 1)
        self.assertIn("Windows", str(self.lines(out)[0]["error"]))

    @WINDOWS_ONLY
    def test_on_windows_the_default_is_that_there_is_no_such_thing(self) -> None:
        self.assertEqual(self.result("terminal"), {"supported": False})
        code, out, _ = self.run_command("terminal", "install")
        self.assertEqual(code, 1)
        self.assertIn("Windows", str(self.lines(out)[0]["error"]))

    def test_an_action_that_does_not_exist_is_refused_by_the_parser(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_command("terminal", "explode")
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
