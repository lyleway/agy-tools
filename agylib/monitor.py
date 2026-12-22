"""`agy-auto --monitor`: what every supervised agy session is doing, one under the other.

A supervised agy hands its status line the newest state of its session, and the supervisor keeps
it in a file named by its own pid (`live/<pid>.json`). This reads the files of the sessions still
running and shows each as that session's HUD does (`hud.render`): what it is doing, the quota left
on its account, the context used, the folder and the conversation. The sessions that want the
user come first.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.hud::Activity, Status, current_branch, parse, render (POS: 会话 HUD)
- agylib.paths::LIVE_DIR (POS: 文件路径常量)
- agylib.status::is_supervisor, parse_processes (POS: 监管状态查看)
[OUTPUT]
- run: agy-auto --monitor 的入口：在终端里每秒刷新，或只输出一次
- collect / frame: 各监管会话的最新状态（需要用户的排前面）；一帧画面的文字
- supervised / Roster / watch: 给定进程里仍是监管者的；只对没见过的进程问 ps 的名册；占住整个屏幕
  反复重绘
[POS] 会话监控面板。把各监管会话的 HUD 放在一起看：谁在干活、谁在等用户、各自账号还剩多少额度。
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from types import FrameType
from typing import NoReturn, TextIO

from agylib import hud
from agylib.errors import UserFacingError
from agylib.hud import Activity, Status
from agylib.paths import LIVE_DIR
from agylib.status import is_supervisor, parse_processes

_USAGE = "用法: agy-auto --monitor [--once]"
_REFRESH_SECONDS = 1.0
_PS_TIMEOUT_SECONDS = 10
_FALLBACK_SIZE = (100, 24)
_RULE_CELLS = 100
# Where each activity stands in the list: what wants the user, what is at work, what waits.
_URGENT = 0
_RANK = {
    Activity.ERROR: _URGENT,
    Activity.CONFIRM: _URGENT,
    Activity.INPUT: _URGENT,
    Activity.REVIEW: _URGENT,
    Activity.WORKING: 1,
    Activity.SUBAGENT: 1,
    Activity.STARTING: 2,
    Activity.IDLE: 3,
}
_UNKNOWN_RANK = 4
# The control sequences of a screen that is drawn over and over.
_ENTER = "\x1b[?1049h\x1b[?25l"  # a screen of its own, without the cursor
_LEAVE = "\x1b[?25h\x1b[?1049l"
_HOME = "\x1b[H"
_ERASE_LINE_END = "\x1b[K"
_ERASE_BELOW = "\x1b[J"


def supervised(pids: Sequence[int]) -> set[int]:
    """Those of the processes `pids` that run agy for a user: an agy-auto or the app's core."""
    if not pids:
        return set()
    try:
        listing = subprocess.run(
            ["ps", "-o", "pid=,ppid=,tty=,command=", "-p", ",".join(map(str, pids))],
            capture_output=True,
            text=True,
            timeout=_PS_TIMEOUT_SECONDS,
            check=False,  # `ps` reports a failure when none of them is left
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise UserFacingError("没能列出正在运行的会话，请稍后再试", str(exc)) from exc
    return {pid for pid, process in parse_processes(listing).items() if is_supervisor(process.argv)}


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)  # signal 0 only tells whether there is such a process
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # someone else's process
    return True


class Roster:
    """Which pids are supervisors, asking `ps` only about a pid not seen before.

    A frame a second would otherwise start `ps` a second, which is nearly all of what a frame
    costs. Whether a pid that runs is a supervisor is settled once; a pid that ended is forgotten,
    so a process that later takes its number is asked about again.
    """

    def __init__(self) -> None:
        self._verdicts: dict[int, bool] = {}

    def __call__(self, pids: Sequence[int]) -> set[int]:
        running = [pid for pid in pids if _running(pid)]
        self._verdicts = {pid: self._verdicts[pid] for pid in running if pid in self._verdicts}
        fresh = [pid for pid in running if pid not in self._verdicts]
        found = supervised(fresh)
        self._verdicts.update({pid: pid in found for pid in fresh})
        return {pid for pid in running if self._verdicts[pid]}


def _rank(status: Status) -> int:
    return _RANK[status.activity] if status.activity else _UNKNOWN_RANK


def collect(
    live_dir: Path, alive: Callable[[Sequence[int]], set[int]] = supervised
) -> list[Status]:
    """The newest status of each supervised session still running, the urgent ones first.

    A session killed without a chance to tidy up leaves its file behind; `alive` names, of the
    pids that own a file, those that still are supervisors.
    """
    files = {int(path.stem): path for path in live_dir.glob("*.json") if path.stem.isdigit()}
    found: list[Status] = []
    for pid in sorted(alive(sorted(files)) & files.keys()):
        try:
            status = hud.parse(files[pid].read_bytes())
        except OSError:
            continue  # the session ended since the folder was listed
        if status is not None:
            found.append(status)
    return sorted(found, key=_rank)


def frame(statuses: Sequence[Status], *, columns: int, color: bool, watching: bool) -> str:
    """One picture of the sessions, with lines at most `columns` cells wide."""
    urgent = sum(_rank(status) == _URGENT for status in statuses)
    head = f"agy管家 · 会话监控 · {len(statuses)} 个会话"
    if urgent:
        head += f" · {urgent} 个需要你处理"
    if watching:
        head += " · Ctrl+C 退出"
    lines = [head, "─" * min(columns, _RULE_CELLS)]
    if not statuses:
        lines.append("还没有受 agy管家 监管的会话在运行。")
    for status in statuses:
        card = hud.render(
            status,
            branch=hud.current_branch(status.cwd),
            elsewhere=frozenset(),
            color=color,
            width=columns,
        )
        lines += [*(card or ["（暂无状态）"]), ""]
    return "\n".join(lines).rstrip("\n")


def _interrupted(signum: int, frame_: FrameType | None) -> NoReturn:
    raise KeyboardInterrupt


def watch(
    draw: Callable[[], str], out: TextIO, sleep: Callable[[float], None] = time.sleep
) -> None:
    """Show `draw()` on a screen of its own, drawn over every second, until the user interrupts."""
    previous = signal.signal(signal.SIGTERM, _interrupted)  # a plain `kill` restores the screen too
    out.write(_ENTER)
    try:
        while True:
            picture = draw().replace("\n", f"{_ERASE_LINE_END}\n")
            out.write(f"{_HOME}{picture}{_ERASE_LINE_END}{_ERASE_BELOW}")
            out.flush()
            sleep(_REFRESH_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        # The terminal may be gone: the screen is then no one's to restore.
        with contextlib.suppress(OSError):
            out.write(_LEAVE)
            out.flush()
        signal.signal(signal.SIGTERM, previous)


def run(args: Sequence[str], *, live_dir: Path = LIVE_DIR, out: TextIO | None = None) -> int:
    """Show the sessions: live in a terminal, once with `--once` or when `out` is no terminal."""
    if list(args) not in ([], ["--once"]):
        print(_USAGE, file=sys.stderr)
        return 2
    if sys.platform == "win32":
        print("agy-auto: Windows 上暂不支持会话监控", file=sys.stderr)
        return 1
    stream = out or sys.stdout
    roster = Roster()
    terminal = stream.isatty()
    watching = terminal and not args
    color = terminal and not os.environ.get("NO_COLOR")

    def draw() -> str:
        columns = shutil.get_terminal_size(_FALLBACK_SIZE).columns
        return frame(collect(live_dir, roster), columns=columns, color=color, watching=watching)

    try:
        if watching:
            watch(draw, stream)
        else:
            stream.write(f"{draw()}\n")
    except UserFacingError as exc:
        print(f"agy-auto: {exc.for_journal()}", file=sys.stderr)
        return 1
    return 0
