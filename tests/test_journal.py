"""Journal and desktop notification: best-effort channels that must never break a session."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agylib.journal import Journal, desktop_notification


class JournalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-journal-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_record_appends_timestamped_lines_and_creates_the_directory(self) -> None:
        path = self.tmp / "nested" / "events.log"
        journal = Journal(path, notifier=lambda _message: None)
        journal.record("第一条")
        journal.record("第二条")
        lines = path.read_text(encoding="utf-8").splitlines()
        stamp = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"
        self.assertRegex(lines[0], rf"^{stamp} \[pid {os.getpid()}\] 第一条$")
        self.assertTrue(lines[1].endswith("第二条"))

    def test_alert_records_and_notifies_exactly_once(self) -> None:
        path = self.tmp / "events.log"
        sent: list[str] = []
        Journal(path, sent.append).alert("需要处理")
        self.assertEqual(sent, ["需要处理"])
        self.assertIn("需要处理", path.read_text(encoding="utf-8"))

    def test_an_alert_keeps_the_technical_cause_in_the_journal_only(self) -> None:
        path = self.tmp / "events.log"
        sent: list[str] = []
        Journal(path, sent.append).alert("没能切换账号", "keychain said no")
        self.assertEqual(sent, ["没能切换账号"])
        self.assertIn("没能切换账号（keychain said no）", path.read_text(encoding="utf-8"))

    def test_an_unwritable_journal_never_raises(self) -> None:
        blocker = self.tmp / "not-a-directory"
        blocker.write_text("x", encoding="utf-8")
        sent: list[str] = []
        journal = Journal(blocker / "events.log", sent.append)
        journal.record("丢失也无妨")
        journal.alert("通知仍应送达")
        self.assertEqual(sent, ["通知仍应送达"])


class DesktopNotificationTest(unittest.TestCase):
    def test_message_and_title_travel_as_arguments_never_inside_the_script(self) -> None:
        from agylib._platform import darwin

        message, title = 'a "quoted" \\ message with `ticks` and $vars', 'T "x"'
        with mock.patch("agylib._platform.darwin.subprocess.run") as run:
            darwin.desktop_notification(message, title)
        command = run.call_args.args[0]
        self.assertEqual((command[0], command[-2:]), ("osascript", [message, title]))
        scripts = [command[i + 1] for i, part in enumerate(command) if part == "-e"]
        self.assertTrue(scripts)
        self.assertTrue(all(text not in script for script in scripts for text in (message, title)))

    def test_the_title_defaults_to_the_command_line_tools_name(self) -> None:
        from agylib._platform import darwin

        with mock.patch("agylib._platform.darwin.subprocess.run") as run:
            if os.name == "nt":
                darwin.desktop_notification("x", "agy-auto")
            else:
                desktop_notification("x")
        self.assertEqual(run.call_args.args[0][-2:], ["x", "agy-auto"])

    def test_missing_or_hanging_osascript_is_swallowed(self) -> None:
        from agylib._platform import darwin

        for error in (FileNotFoundError("osascript"), subprocess.TimeoutExpired("osascript", 10)):
            with (
                self.subTest(error=type(error).__name__),
                mock.patch("agylib._platform.darwin.subprocess.run", side_effect=error),
            ):
                darwin.desktop_notification("x", "agy-auto")


if __name__ == "__main__":
    unittest.main()
