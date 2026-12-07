"""agy-auto --status: telling supervised agy sessions from plain ones in the process table."""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import unittest
from unittest import mock

from agylib import status
from agylib.rotation_groups import RotationGroups
from agylib.status import Session, find_sessions, parse_processes, render

GROUPS = RotationGroups(
    {"Pro": ("a@x.com", "b@x.com", "c@x.com"), "Solo": ("d@x.com",)}, ("m@x.com",)
)
# pid, ppid, tty, command: a plain session in an old tab, a supervised one (the agy-auto
# script runs under its interpreter), and processes that are not sessions: a helper with
# no terminal, the background updater (which may share its parent's terminal), a
# program that merely mentions agy.
TABLE = """\
    1     0 ??       /sbin/launchd
 2000  1500 ttys001  -zsh -g --no_rcs
 2100  2000 ttys001  agy -c
 3000  1500 ttys002  /opt/py/Python /Users/u/.local/bin/agy-auto --model m
 3100  3000 ttys002  /Users/u/.local/bin/agy --model m --conversation=abc -i 继续
 3200  3100 ttys002  /Users/u/.local/bin/agy --bg-updater
 4000  1500 ??       /Users/u/.local/bin/agy mic-serve
 4100  1500 ttys003  vim agy.txt
 4200  1500 ttys004
 not a process row
"""


class ParseTest(unittest.TestCase):
    def test_rows_are_indexed_by_pid_and_malformed_lines_are_skipped(self) -> None:
        processes = parse_processes(TABLE)
        self.assertEqual(sorted(processes), [1, 2000, 2100, 3000, 3100, 3200, 4000, 4100])
        agy = processes[3100]
        self.assertEqual((agy.parent, agy.tty), (3000, "ttys002"))
        self.assertEqual(agy.argv[:3], ("/Users/u/.local/bin/agy", "--model", "m"))


class FindSessionsTest(unittest.TestCase):
    def test_a_session_is_supervised_exactly_when_agy_auto_is_its_parent(self) -> None:
        self.assertEqual(
            find_sessions(parse_processes(TABLE)),
            [Session(2100, "ttys001", None), Session(3100, "ttys002", 3000)],
        )

    def test_a_supervisor_run_with_interpreter_flags_still_counts(self) -> None:
        table = "10 1 ttys001 python3 -u /x/agy-auto\n11 10 ttys001 /x/agy\n"
        self.assertEqual(find_sessions(parse_processes(table)), [Session(11, "ttys001", 10)])

    def test_agy_core_launch_session_is_also_recognized_as_supervised(self) -> None:
        table = (
            "20 1 ttys005 /usr/bin/python3 /app/bin/agy-core launch --account a@x.com\n"
            "21 20 ttys005 /usr/local/bin/agy\n"
        )
        self.assertEqual(find_sessions(parse_processes(table)), [Session(21, "ttys005", 20)])

    def test_an_orphaned_session_is_not_supervised(self) -> None:
        table = "11 999 ttys001 agy\n"
        self.assertEqual(find_sessions(parse_processes(table)), [Session(11, "ttys001", None)])

    def test_no_agy_means_no_sessions(self) -> None:
        self.assertEqual(find_sessions(parse_processes("1 0 ?? /sbin/launchd\n")), [])


class RenderTest(unittest.TestCase):
    def test_unsupervised_sessions_are_called_out_with_how_to_reopen_them(self) -> None:
        sessions = [Session(2100, "ttys001", None), Session(3100, "ttys002", 3000)]
        text = render(sessions, GROUPS, None)
        self.assertIn(
            "自动轮换分组: Pro 3 个账号；Solo 1 个账号（不足 2 个，不会自动切换）；"
            "另有 1 个账号未加入分组，不参与",
            text,
        )
        self.assertIn("钩子: 正常", text)
        self.assertIn("2 个，其中 1 个未受监管", text)
        self.assertIn("pid 2100  ttys001  ✗ 未监管", text)
        self.assertIn("pid 3100  ttys002  ✓ 受 agy-auto (pid 3000) 监管", text)
        self.assertIn("--conversation=<会话 ID>", text)

    def test_when_everything_is_covered_nothing_needs_reopening(self) -> None:
        text = render([Session(3100, "ttys002", 3000)], GROUPS, None)
        self.assertIn("其中 0 个未受监管", text)
        self.assertNotIn("--conversation=<会话 ID>", text)

    def test_hook_problems_are_reported(self) -> None:
        text = render([], GROUPS, "未安装 agy 钩子")
        self.assertIn("钩子: 未安装 agy 钩子", text)
        self.assertIn("没有正在运行的 agy 会话", text)

    def test_without_any_group_nothing_is_switched_automatically(self) -> None:
        text = render([], RotationGroups({}, ("a@x.com",)), None)
        self.assertIn("自动轮换分组: 没有（账号都未加入分组，自动切换不会启用）", text)


@unittest.skipIf(sys.platform == "win32", "POSIX ps table runner")
class RunTest(unittest.TestCase):
    def run_status(self, result: object) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch("agylib.status.subprocess.run", side_effect=[result]),
            mock.patch("agylib.status.load_rotation_groups", return_value=GROUPS),
            mock.patch("agylib.status.hooks.problem", return_value=None),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = status.run()
        return code, out.getvalue(), err.getvalue()

    def test_reports_the_live_process_table(self) -> None:
        done = subprocess.CompletedProcess([], 0, stdout=TABLE)
        code, out, err = self.run_status(done)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("pid 2100  ttys001  ✗ 未监管", out)

    def test_an_unreadable_process_table_is_an_error_not_an_all_clear(self) -> None:
        code, out, err = self.run_status(OSError("ps missing"))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("ps missing", err)


if __name__ == "__main__":
    unittest.main()
