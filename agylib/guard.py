"""The guard: a one-time warning in an agy session that no agy-auto supervises.

A plain `agy` (a terminal tab opened before the alias existed, another shell, a launcher)
never reaches the supervisor, so its quota error ends the turn instead of switching
accounts, and nothing on screen says it would. agy runs this as a PreInvocation hook
before every model call; for such a session the first call carries one error row in the
TUI that names the command reopening the conversation under supervision. The model never
sees that row, and the model call itself goes ahead.

Sessions that are supervised, or that agy-auto deliberately left alone, are answered by
the `agy-auto-guard` shell script before Python starts; print mode and subcommands are
skipped here, since an error row would fail a script's `agy -p`.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.argv::should_supervise (POS: 命令行参数判定)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::GUARD_DIR (POS: 文件路径常量)
[OUTPUT]
- run: guard 钩子入口
- respond: 对一次 PreInvocation 事件，每个 agy 只提示一次，其余回答 {}
- warning_text / find_agy: 生成提示文案；找到运行钩子的 agy 进程
[POS] 未监管会话提示。为没有 agy-auto 监管的 agy 会话做一次性警告，且绝不拖慢 agy。
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from agylib import _platform
from agylib.argv import should_supervise
from agylib.journal import Journal
from agylib.paths import GUARD_DIR

# All the `ps` calls that locate agy share this budget: agy cuts the hook off after
# HOOK_TIMEOUT_SECONDS, and a stuck `ps` must not stall every model call that long.
_LOCATE_BUDGET_SECONDS = 3.0
# hook command -> sh -> agy: a few hops reach agy; a chain without one is not an agy session.
_MAX_HOPS = 8
_NO_TERMINAL = "??"
# `ps -o lstart` prints "Tue Nov 17 16:21:48 2026".
_START_TIME_FIELDS = 5
# A marker only has to outlive its agy; the start time in its name keeps a reused pid apart.
_MARKER_MAX_AGE_SECONDS = 14 * 24 * 3600
_NO_REPLY = "{}"


@dataclass(frozen=True)
class AgyProcess:
    pid: int
    started: str
    interactive: bool
    args: tuple[str, ...]


def _ps_row(pid: int, timeout: float) -> tuple[int, str, str, tuple[str, ...]] | None:
    """(parent pid, tty, start time, argv) of `pid`; None when it is gone or unreadable."""
    try:
        listing = subprocess.run(
            ["ps", "-o", "ppid=,tty=,lstart=,command=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            # The start time's layout depends on the locale.
            env={**os.environ, "LC_ALL": "C"},
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    fields = listing.split()
    command_at = 2 + _START_TIME_FIELDS
    if len(fields) <= command_at or not fields[0].isdigit():
        return None
    return int(fields[0]), fields[1], " ".join(fields[2:command_at]), tuple(fields[command_at:])


def _lookup_row(pid: int, timeout: float) -> tuple[int, str, str, tuple[str, ...]] | None:
    if sys.platform == "win32":
        row = _platform.ps_ancestor_row(pid, timeout)
        if row is None:
            return None
        return row.ppid, row.tty, row.started, row.argv
    return _ps_row(pid, timeout)


def find_agy(start_pid: int) -> AgyProcess | None:
    """The agy process that ran the hook: the nearest ancestor of `start_pid` named agy."""
    pid = start_pid
    deadline = time.monotonic() + _LOCATE_BUDGET_SECONDS
    for _ in range(_MAX_HOPS):
        remaining = deadline - time.monotonic()
        row = _lookup_row(pid, remaining) if remaining > 0 else None
        if row is None:
            return None
        parent, tty, started, argv = row
        if argv and Path(argv[0]).name.lower() in ("agy", "agy.exe"):
            return AgyProcess(pid, started, tty != _NO_TERMINAL, argv[1:])
        if parent <= 1 or parent == pid:
            return None
        pid = parent
    return None


def _prune(directory: Path) -> None:
    cutoff = time.time() - _MARKER_MAX_AGE_SECONDS
    for marker in directory.iterdir():
        with contextlib.suppress(OSError):
            if marker.stat().st_mtime < cutoff:
                marker.unlink()


def _claim_warning(agy: AgyProcess, directory: Path) -> bool:
    """True for the first call from this agy process, False once it has been warned.

    The marker is created exclusively, so two calls racing for it cannot both win.
    """
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    _prune(directory)
    started = "".join(char if char.isalnum() else "_" for char in agy.started)
    try:
        with (directory / f"{agy.pid}-{started}").open("x"):
            return True
    except FileExistsError:
        return False


def _conversation_id(raw_payload: str) -> str:
    try:
        payload: object = json.loads(raw_payload)
    except ValueError:
        return ""
    value = payload.get("conversationId") if isinstance(payload, dict) else None
    return value if isinstance(value, str) else ""


def warning_text(conversation_id: str) -> str:
    resume = f"`agy --conversation={conversation_id}`" if conversation_id else "`agy`"
    # agy keeps the row in the conversation and shows it again whenever it is reopened, so
    # it describes that launch rather than "this session", which would be wrong by then.
    return (
        "[agy-auto] 这次启动的 agy 未受监管：账号额度用尽时不会自动切换账号。"
        f"请退出后在新开的终端标签页里用 {resume} 续接；"
        "`agy-auto --status` 可查看哪些会话未被覆盖。"
    )


def respond(raw_payload: str, agy: AgyProcess | None, directory: Path, journal: Journal) -> str:
    """The hook's stdout for one PreInvocation event: the warning once per agy, else `{}`."""
    if agy is None or not should_supervise(agy.args, agy.interactive):
        return _NO_REPLY
    if not _claim_warning(agy, directory):
        return _NO_REPLY
    journal.record(f"agy 会话 pid {agy.pid} 未受监管，已在界面提示")
    step = {"errorMessage": {"userMessage": warning_text(_conversation_id(raw_payload))}}
    return json.dumps({"injectSteps": [step]})


def run() -> int:
    """Entry of `agy-auto --guard`: answer the hook; never fails, so agy is never held up."""
    journal = Journal()
    try:
        reply = respond(sys.stdin.read(), find_agy(os.getppid()), GUARD_DIR, journal)
    except Exception as exc:
        reply = _NO_REPLY
        journal.record(f"未监管提示出错，已放行: {exc!r}")
    print(reply)
    return 0
