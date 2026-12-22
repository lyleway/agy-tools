"""The session monitor's screen: how a frame is drawn, how it holds the terminal, how it ends."""

from __future__ import annotations

import contextlib
import io
import os
import signal
import sys
import unittest
from unittest import mock

from agylib import hud, monitor
from agylib.errors import UserFacingError
from agylib.hud import Status
from tests.monitor_env import (
    ESCAPES,
    POSIX_ONLY,
    SUPERVISOR,
    LiveFolderTestCase,
    Terminal,
    all_running,
    cells,
    ps_rows,
    status_of,
)

ENTER, LEAVE = "\x1b[?1049h\x1b[?25l", "\x1b[?25h\x1b[?1049l"
HOME, ERASE_LINE_END, ERASE_BELOW = "\x1b[H", "\x1b[K", "\x1b[J"
QUOTA = " · 5小时 ███░░░░░ 剩38% ↻3时05分 · 每周 ██████░░ 剩80% ↻5天6时"
CONFIRM_CONTEXT = "上下文 ▎░░░░░░░░░░░░░░░ 2% · 0.9万 / 51.2万"
IDLE_CONTEXT = "上下文 ▎░░░░░░░░░░░░░░░ 2% · 1.0万 / 51.2万"


class FrameTest(unittest.TestCase):
    def _frame(self, *statuses: Status, columns: int = 100, watching: bool = False) -> str:
        return monitor.frame(statuses, columns=columns, color=False, watching=watching)

    def test_the_head_counts_the_sessions_and_those_that_need_the_user(self) -> None:
        head = self._frame(
            status_of("working"), status_of("confirm"), status_of("idle", agent_state="error")
        ).splitlines()[0]
        self.assertEqual(head, "agy管家 · 会话监控 · 3 个会话 · 2 个需要你处理")

    def test_the_head_does_not_call_for_the_user_when_no_one_is_needed(self) -> None:
        head = self._frame(status_of("working"), status_of("idle")).splitlines()[0]
        self.assertEqual(head, "agy管家 · 会话监控 · 2 个会话")

    def test_a_live_screen_tells_how_to_leave(self) -> None:
        self.assertIn("Ctrl+C 退出", self._frame(watching=True).splitlines()[0])
        self.assertNotIn("Ctrl+C", self._frame(watching=False))

    def test_without_sessions_it_says_so(self) -> None:
        self.assertEqual(self._frame().splitlines()[2:], ["还没有受 agy管家 监管的会话在运行。"])

    def test_each_session_is_shown_as_its_hud_shows_it(self) -> None:
        lines = self._frame(
            status_of("confirm", cwd="/work/api"), status_of("idle", cwd="/work/web")
        )
        self.assertEqual(
            lines.splitlines()[2:],
            [
                f"⚑ 待确认{QUOTA}",
                CONFIRM_CONTEXT,
                "a@x.com (Google AI Pro) · api · Fix Login Bug",
                "",
                f"○ 空闲{QUOTA}",
                IDLE_CONTEXT,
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
                [status_of(name) for name in names], columns=columns, color=True, watching=True
            )
            for line in frame.splitlines():
                self.assertLessEqual(cells(line), columns, (columns, line))

    def test_it_keeps_the_colours_of_the_hud_when_asked_to(self) -> None:
        frame = monitor.frame([status_of("confirm")], columns=100, color=True, watching=False)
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
        with ps_rows(f"11 1 ttys001 {SUPERVISOR}"), all_running():
            code, out, err = self._run()
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("agy管家 · 会话监控 · 1 个会话 · 1 个需要你处理\n"))
        self.assertEqual((ESCAPES.sub("", out), "Ctrl+C" in out), (out, False))

    @POSIX_ONLY
    def test_once_in_a_terminal_draws_one_coloured_picture(self) -> None:
        self.live(11, "confirm")
        out = Terminal()
        with (
            ps_rows(f"11 1 ttys001 {SUPERVISOR}"),
            all_running(),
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
            ps_rows(f"11 1 ttys001 {SUPERVISOR}"),
            all_running(),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
        ):
            self._run("--once", out=out)
        self.assertEqual(ESCAPES.sub("", out.getvalue()), out.getvalue())

    @POSIX_ONLY
    def test_in_a_terminal_it_watches(self) -> None:
        self.live(11, "working")
        out = Terminal()
        with (
            ps_rows(f"11 1 ttys001 {SUPERVISOR}"),
            all_running(),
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
            all_running(),
            mock.patch("agylib.monitor.subprocess.run", side_effect=FileNotFoundError("ps")),
        ):
            self.assertEqual(
                self._run("--once"), (1, "", "agy-auto: 没能列出正在运行的会话，请稍后再试（ps）\n")
            )


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
