"""The session monitor: which sessions it lists, in what order, and how it holds the screen."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import unicodedata
import unittest
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from unittest import mock

from agylib import hud, monitor
from agylib.errors import UserFacingError
from agylib.hud import Activity, Status
from tests.support import recorded_status
from tests.tmpdir import TempDirTestCase

ENTER, LEAVE = "\x1b[?1049h\x1b[?25l", "\x1b[?25h\x1b[?1049l"
HOME, ERASE_LINE_END, ERASE_BELOW = "\x1b[H", "\x1b[K", "\x1b[J"
ESCAPES = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SUPERVISOR = "/usr/bin/python3 /Users/me/.local/bin/agy-auto"
QUOTA = " · 5小时 ███░░░░░ 剩38% ↻3时05分 · 每周 ██████░░ 剩80% ↻5天6时 · 上下文 ░░░░░░░░ 已用3%"
POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the monitor reads POSIX process tables")


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _cells(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in ESCAPES.sub("", text))


def _status(name: str, **changes: object) -> Status:
    status = hud.parse(json.dumps(recorded_status(name, **changes)))
    assert status is not None
    return status


def _ps(*rows: str) -> AbstractContextManager[mock.MagicMock | mock.AsyncMock]:
    """`subprocess.run` answering as `ps` with the rows `pid ppid tty command`."""
    done = subprocess.CompletedProcess([], 0, stdout="".join(f"{row}\n" for row in rows))
    return mock.patch("agylib.monitor.subprocess.run", return_value=done)


def _running() -> AbstractContextManager[mock.MagicMock | mock.AsyncMock]:
    """Every pid names a running process, whatever the system has under that number."""
    return mock.patch("agylib.monitor._running", return_value=True)


class LiveFolderTestCase(TempDirTestCase):
    def live(self, pid: int, name: str = "idle", **changes: object) -> None:
        text = json.dumps(recorded_status(name, **changes))
        (self.tmp / f"{pid}.json").write_text(text, encoding="utf-8")


class CollectTest(LiveFolderTestCase):
    def _activities(self, alive: Callable[[Sequence[int]], set[int]]) -> list[Activity | None]:
        return [status.activity for status in monitor.collect(self.tmp, alive)]

    def test_only_the_sessions_still_supervised_are_listed(self) -> None:
        self.live(11, "working")
        self.live(12, "idle")
        asked: list[Sequence[int]] = []

        def alive(pids: Sequence[int]) -> set[int]:
            asked.append(pids)
            return {11}

        self.assertEqual(self._activities(alive), [Activity.WORKING])
        self.assertEqual(asked, [[11, 12]])

    def test_what_wants_the_user_comes_first_then_what_works_then_what_waits(self) -> None:
        for pid, name in enumerate(
            ("idle", "starting", "working", "confirm", "review", "subagent_idle", "question"), 1
        ):
            self.live(pid, name)
        self.live(8, "idle", agent_state="error")
        self.assertEqual(
            self._activities(lambda pids: set(pids)),
            [
                *(Activity.CONFIRM, Activity.REVIEW, Activity.INPUT, Activity.ERROR),
                *(Activity.WORKING, Activity.SUBAGENT, Activity.STARTING, Activity.IDLE),
            ],
        )

    def test_a_status_that_says_nothing_of_the_activity_comes_last(self) -> None:
        (self.tmp / "1.json").write_text("{}", encoding="utf-8")
        self.live(2, "idle")
        self.assertEqual(self._activities(lambda pids: set(pids)), [Activity.IDLE, None])

    def test_files_that_are_no_session_are_left_alone(self) -> None:
        (self.tmp / "notes.json").write_text("{}", encoding="utf-8")
        (self.tmp / "12.json.345").write_text("{}", encoding="utf-8")  # half published
        (self.tmp / "12.txt").write_text("{}", encoding="utf-8")
        asked: list[Sequence[int]] = []

        def alive(pids: Sequence[int]) -> set[int]:
            asked.append(pids)
            return set()

        monitor.collect(self.tmp, alive)
        self.assertEqual(asked, [[]])

    def test_what_is_no_status_is_skipped(self) -> None:
        (self.tmp / "1.json").write_text("not json", encoding="utf-8")
        (self.tmp / "2.json").write_text("[1]", encoding="utf-8")
        (self.tmp / "3.json").mkdir()
        self.live(4, "idle")
        self.assertEqual(self._activities(lambda pids: set(pids)), [Activity.IDLE])

    def test_a_session_that_ends_while_the_folder_is_read_is_skipped(self) -> None:
        self.live(1, "working")
        self.live(2, "idle")

        def alive(pids: Sequence[int]) -> set[int]:
            (self.tmp / "1.json").unlink()
            return set(pids)

        self.assertEqual(self._activities(alive), [Activity.IDLE])

    def test_a_supervisor_without_a_file_is_ignored(self) -> None:
        self.live(11, "working")
        self.assertEqual(self._activities(lambda pids: {11, 999}), [Activity.WORKING])

    def test_without_sessions_no_process_is_listed(self) -> None:
        with mock.patch("agylib.monitor.subprocess.run", side_effect=AssertionError("no ps")):
            self.assertEqual(monitor.collect(self.tmp / "missing"), [])
            self.assertEqual(monitor.collect(self.tmp), [])


class SupervisedTest(TempDirTestCase):
    def test_an_agy_auto_and_the_app_core_are_supervisors(self) -> None:
        with _ps(
            f"11 1 ttys001 {SUPERVISOR} --flag",
            "12 1 ttys002 -zsh",
            "13 1 ?? /Applications/agy.app/Contents/Resources/core/bin/agy-core launch --a b",
        ) as run:
            self.assertEqual(monitor.supervised([11, 12, 13]), {11, 13})
        self.assertEqual(run.call_args.args[0][-2:], ["-p", "11,12,13"])

    def test_no_process_asks_nothing(self) -> None:
        with mock.patch("agylib.monitor.subprocess.run", side_effect=AssertionError("no ps")):
            self.assertEqual(monitor.supervised([]), set())

    def test_a_ps_that_cannot_run_is_reported_in_words(self) -> None:
        for failure in (FileNotFoundError("ps"), subprocess.TimeoutExpired("ps", 10)):
            with (
                self.subTest(failure=type(failure).__name__),
                mock.patch("agylib.monitor.subprocess.run", side_effect=failure),
                self.assertRaises(UserFacingError) as caught,
            ):
                monitor.supervised([1])
            self.assertEqual(str(caught.exception), "没能列出正在运行的会话，请稍后再试")

    @POSIX_ONLY
    def test_the_real_ps_tells_a_supervisor_from_another_process_and_from_one_that_ended(
        self,
    ) -> None:
        child = self._start("agy-auto")
        self.assertEqual(monitor.supervised([child.pid, os.getpid()]), {child.pid})
        child.kill()
        child.wait()
        self.assertEqual(monitor.supervised([child.pid]), set())

    @POSIX_ONLY
    def test_a_roster_follows_real_processes(self) -> None:
        supervisor, other = self._start("agy-auto"), self._start("tool")
        roster = monitor.Roster()
        self.assertEqual(roster([supervisor.pid, other.pid]), {supervisor.pid})
        supervisor.kill()
        supervisor.wait()
        self.assertEqual(roster([supervisor.pid, other.pid]), set())

    def _start(self, name: str) -> subprocess.Popen[bytes]:
        """A process that sleeps, as the script `name` run by the interpreter."""
        script = self.tmp / name
        script.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
        process = subprocess.Popen([sys.executable, str(script)])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process


class RosterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.running = {1, 2, 3}
        self.supervisors = {1, 3}
        self.asked: list[list[int]] = []

        def supervised(pids: Sequence[int]) -> set[int]:
            self.asked.append(list(pids))
            return self.supervisors & set(pids)

        for name, replacement in (
            ("_running", lambda pid: pid in self.running),
            ("supervised", supervised),
        ):
            patcher = mock.patch(f"agylib.monitor.{name}", replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.roster = monitor.Roster()

    def _asks(self) -> list[list[int]]:
        return [pids for pids in self.asked if pids]

    def test_it_names_the_supervisors_among_the_pids_that_run(self) -> None:
        self.assertEqual(self.roster([1, 2, 3, 4]), {1, 3})
        self.assertEqual(self._asks(), [[1, 2, 3]])

    def test_a_pid_is_asked_about_once_supervisor_or_not(self) -> None:
        for _ in range(3):
            self.assertEqual(self.roster([1, 2]), {1})
        self.assertEqual(self._asks(), [[1, 2]])

    def test_a_pid_that_ended_is_forgotten_so_whoever_takes_its_number_is_asked(self) -> None:
        self.assertEqual(self.roster([1]), {1})
        self.running.discard(1)
        self.assertEqual(self.roster([1]), set())
        self.running.add(1)  # another process took the number
        self.supervisors.discard(1)
        self.assertEqual(self.roster([1]), set())
        self.assertEqual(self._asks(), [[1], [1]])


class FrameTest(unittest.TestCase):
    def _frame(self, *statuses: Status, columns: int = 100, watching: bool = False) -> str:
        return monitor.frame(statuses, columns=columns, color=False, watching=watching)

    def test_the_head_counts_the_sessions_and_those_that_need_the_user(self) -> None:
        head = self._frame(
            _status("working"), _status("confirm"), _status("idle", agent_state="error")
        ).splitlines()[0]
        self.assertEqual(head, "agy管家 · 会话监控 · 3 个会话 · 2 个需要你处理")

    def test_the_head_does_not_call_for_the_user_when_no_one_is_needed(self) -> None:
        head = self._frame(_status("working"), _status("idle")).splitlines()[0]
        self.assertEqual(head, "agy管家 · 会话监控 · 2 个会话")

    def test_a_live_screen_tells_how_to_leave(self) -> None:
        self.assertIn("Ctrl+C 退出", self._frame(watching=True).splitlines()[0])
        self.assertNotIn("Ctrl+C", self._frame(watching=False))

    def test_without_sessions_it_says_so(self) -> None:
        self.assertEqual(self._frame().splitlines()[2:], ["还没有受 agy管家 监管的会话在运行。"])

    def test_each_session_is_shown_as_its_hud_shows_it(self) -> None:
        lines = self._frame(_status("confirm", cwd="/work/api"), _status("idle", cwd="/work/web"))
        self.assertEqual(
            lines.splitlines()[2:],
            [
                f"⚑ 待确认{QUOTA}",
                "a@x.com (Google AI Pro) · api · Fix Login Bug",
                "",
                f"○ 空闲{QUOTA}",
                "a@x.com (Google AI Pro) · web · Fix Login Bug",
            ],
        )

    def test_a_status_with_nothing_to_show_is_still_a_session(self) -> None:
        empty = hud.parse("{}")
        assert empty is not None
        self.assertEqual(self._frame(empty).splitlines()[2:], ["（暂无状态）"])

    def test_no_line_is_wider_than_the_terminal(self) -> None:
        names = ("working", "confirm", "idle", "subagents", "starting")
        for columns in (60, 100, 200):
            frame = monitor.frame(
                [_status(name) for name in names], columns=columns, color=True, watching=True
            )
            for line in frame.splitlines():
                self.assertLessEqual(_cells(line), columns, (columns, line))

    def test_it_keeps_the_colours_of_the_hud_when_asked_to(self) -> None:
        frame = monitor.frame([_status("confirm")], columns=100, color=True, watching=False)
        self.assertRegex(frame, r"\x1b\[33;1m⚑ 待确认")


class WatchTest(unittest.TestCase):
    def _watch(self, frames: list[str], sleeps: int, out: io.StringIO | None = None) -> str:
        """What `watch` writes when it is interrupted by the sleep after the `sleeps`-th frame."""
        out = io.StringIO() if out is None else out
        shown = iter(frames)
        slept: list[float] = []

        def sleep(seconds: float) -> None:
            slept.append(seconds)
            if len(slept) == sleeps:
                raise KeyboardInterrupt

        monitor.watch(lambda: next(shown), out, sleep)
        self.assertEqual(slept, [1.0] * sleeps)
        return out.getvalue()

    def test_it_draws_over_a_screen_of_its_own_and_gives_it_back(self) -> None:
        self.assertEqual(
            self._watch(["one\ntwo", "three"], sleeps=2),
            ENTER
            + HOME
            + f"one{ERASE_LINE_END}\ntwo{ERASE_LINE_END}{ERASE_BELOW}"
            + HOME
            + f"three{ERASE_LINE_END}{ERASE_BELOW}"
            + LEAVE,
        )

    def test_a_failure_while_drawing_still_gives_the_screen_back(self) -> None:
        out = io.StringIO()
        with self.assertRaises(UserFacingError):
            monitor.watch(mock.Mock(side_effect=UserFacingError("no ps")), out)
        self.assertEqual(out.getvalue(), ENTER + LEAVE)

    def test_a_terminal_that_is_gone_hides_the_interruption_of_no_one(self) -> None:
        class Gone(io.StringIO):
            def write(self, text: str, /) -> int:
                if text == LEAVE:
                    raise BrokenPipeError
                return super().write(text)

        self.assertTrue(self._watch(["x"], sleeps=1, out=Gone()).startswith(ENTER))

    @POSIX_ONLY
    def test_a_plain_kill_ends_it_as_ctrl_c_does(self) -> None:
        before = signal.getsignal(signal.SIGTERM)
        out = io.StringIO()
        killed: list[float] = []

        def kill(seconds: float) -> None:
            killed.append(seconds)
            os.kill(os.getpid(), signal.SIGTERM)

        monitor.watch(lambda: "x", out, kill)
        self.assertEqual((killed, out.getvalue().endswith(LEAVE)), ([1.0], True))
        self.assertIs(signal.getsignal(signal.SIGTERM), before)


class RunTest(LiveFolderTestCase):
    def _run(self, *args: str, out: io.StringIO | None = None) -> tuple[int, str, str]:
        out, err = out or io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = monitor.run(args, live_dir=self.tmp, out=out)
        return code, out.getvalue(), err.getvalue()

    def test_other_arguments_get_the_usage(self) -> None:
        self.assertEqual(self._run("--watch"), (2, "", "用法: agy-auto --monitor [--once]\n"))
        self.assertEqual(self._run("--once", "x")[0], 2)

    def test_windows_has_no_live_payloads_to_show(self) -> None:
        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(self._run("--once"), (1, "", "agy-auto: Windows 上暂不支持会话监控\n"))

    @POSIX_ONLY
    def test_into_no_terminal_it_writes_one_plain_picture(self) -> None:
        self.live(11, "confirm")
        with _ps(f"11 1 ttys001 {SUPERVISOR}"), _running():
            code, out, err = self._run()
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("agy管家 · 会话监控 · 1 个会话 · 1 个需要你处理\n"))
        self.assertEqual((ESCAPES.sub("", out), "Ctrl+C" in out), (out, False))

    @POSIX_ONLY
    def test_once_in_a_terminal_draws_one_coloured_picture(self) -> None:
        self.live(11, "confirm")
        out = Terminal()
        with (
            _ps(f"11 1 ttys001 {SUPERVISOR}"),
            _running(),
            mock.patch.dict(os.environ, {"NO_COLOR": ""}),
        ):
            self.assertEqual(self._run("--once", out=out)[0], 0)
        self.assertIn("\x1b[33;1m⚑ 待确认", out.getvalue())
        self.assertNotIn(ENTER, out.getvalue())
        self.assertNotIn("Ctrl+C", out.getvalue())

    @POSIX_ONLY
    def test_no_color_is_kept_in_a_terminal(self) -> None:
        self.live(11, "confirm")
        out = Terminal()
        with (
            _ps(f"11 1 ttys001 {SUPERVISOR}"),
            _running(),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
        ):
            self._run("--once", out=out)
        self.assertEqual(ESCAPES.sub("", out.getvalue()), out.getvalue())

    @POSIX_ONLY
    def test_in_a_terminal_it_watches(self) -> None:
        self.live(11, "working")
        out = Terminal()
        with (
            _ps(f"11 1 ttys001 {SUPERVISOR}"),
            _running(),
            mock.patch("agylib.monitor.watch") as watch,
        ):
            self.assertEqual(self._run(out=out)[0], 0)
        draw, stream = watch.call_args.args
        self.assertIs(stream, out)
        self.assertIn("Ctrl+C 退出", draw().splitlines()[0])

    @POSIX_ONLY
    def test_a_ps_that_cannot_run_ends_it_with_the_reason(self) -> None:
        self.live(11, "working")
        with (
            _running(),
            mock.patch("agylib.monitor.subprocess.run", side_effect=FileNotFoundError("ps")),
        ):
            self.assertEqual(
                self._run("--once"), (1, "", "agy-auto: 没能列出正在运行的会话，请稍后再试（ps）\n")
            )


if __name__ == "__main__":
    unittest.main()
