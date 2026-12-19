"""`agy-auto --status`: which of the running agy sessions automatic switching covers.

Only a session started through agy-auto is covered. One started from a shell that never
loaded the `agy` alias (a terminal tab opened earlier) is plain agy, and nothing in it
shows that; this lists the difference.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.hooks (POS: agy 钩子配置)
- agylib.paths::CLI_SKILLS_DIR (POS: 文件路径常量)
- agylib.rotation_groups::RotationGroups, load_rotation_groups (POS: 轮换分组)
[OUTPUT]
- run / render: 输出自动轮换分组、钩子状态与各 agy 会话是否受监管
- find_sessions / parse_processes / is_supervisor: 从进程表找出用户面前的 agy 会话及其上层的监管者；
  一个进程是不是监管者
- Process / Session: 进程表里的一个进程；一个 agy 会话及其监管者
[POS] 监管状态查看。agy-auto --status：列出自动轮换分组与钩子状态，并区分进程表里受监管与未受监管的
      agy 会话。
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib import _platform, hooks
from agylib.paths import CLI_SKILLS_DIR
from agylib.rotation_groups import RotationGroups, load_rotation_groups

_PS_COMMAND = ["ps", "-axo", "pid=,ppid=,tty=,command="]
_PS_TIMEOUT_SECONDS = 10
_NO_TERMINAL = "??"
# The supervisor is a Python script: its name is the script's, right after the interpreter.
_SUPERVISOR_ARGV_WINDOW = 3
_REOPEN_HINT_DARWIN = (
    "未监管的会话需要重新打开: 在新的终端标签页（或先执行 source ~/.zshrc）里用 agy 启动，"
    "原会话用 agy --conversation=<会话 ID> 续接。"
)
_REOPEN_HINT_WIN32 = (
    "未监管的会话需要重新打开: 在新终端里用 agy-auto 启动，"
    "原会话用 agy --conversation=<会话 ID> 续接。"
)
_REOPEN_HINT = _REOPEN_HINT_WIN32 if sys.platform == "win32" else _REOPEN_HINT_DARWIN


@dataclass(frozen=True)
class Process:
    pid: int
    parent: int
    tty: str
    argv: tuple[str, ...]


@dataclass(frozen=True)
class Session:
    pid: int
    tty: str
    supervisor: int | None  # pid of the agy-auto that started it


def parse_processes(table: str) -> dict[int, Process]:
    """The rows of `ps -axo pid=,ppid=,tty=,command=`, by pid; anything else is skipped."""
    processes: dict[int, Process] = {}
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 4 or not (fields[0].isdigit() and fields[1].isdigit()):
            continue
        pid = int(fields[0])
        processes[pid] = Process(pid, int(fields[1]), fields[2], tuple(fields[3:]))
    return processes


def _named(token: str, name: str) -> bool:
    stem = Path(token).name.lower()
    return stem in (name, f"{name}.exe")


def is_supervisor(argv: tuple[str, ...]) -> bool:
    tokens = argv[:_SUPERVISOR_ARGV_WINDOW]
    if any(_named(token, "agy-auto") for token in tokens):
        return True
    return any(_named(token, "agy-core") for token in tokens) and any(
        token == "launch" for token in argv[: _SUPERVISOR_ARGV_WINDOW + 2]
    )


def find_sessions(processes: Mapping[int, Process]) -> list[Session]:
    """The agy processes a user sits in front of, each with the agy-auto above it, if any."""
    sessions: list[Session] = []
    for process in sorted(processes.values(), key=lambda p: p.pid):
        # The background updater and other helpers run without a terminal.
        if (
            not process.argv
            or not _named(process.argv[0], "agy")
            or process.tty == _NO_TERMINAL
            or "--bg-updater" in process.argv
        ):
            continue
        parent = processes.get(process.parent)
        supervised = parent is not None and is_supervisor(parent.argv)
        sessions.append(
            Session(process.pid, process.tty, parent.pid if parent and supervised else None)
        )
    return sessions


def _describe(groups: RotationGroups) -> str:
    if not groups.members:
        return "没有（账号都未加入分组，自动切换不会启用）"
    parts = [
        f"{name} {len(emails)} 个账号{'' if len(emails) >= 2 else '（不足 2 个，不会自动切换）'}"
        for name, emails in groups.members.items()
    ]
    if groups.ungrouped:
        parts.append(f"另有 {len(groups.ungrouped)} 个账号未加入分组，不参与")
    return "；".join(parts)


def render(sessions: Sequence[Session], groups: RotationGroups, hook_problem: str | None) -> str:
    lines = [f"自动轮换分组: {_describe(groups)}", f"钩子: {hook_problem or '正常'}"]
    if not sessions:
        lines.append("没有正在运行的 agy 会话")
        return "\n".join(lines)
    uncovered = [session for session in sessions if session.supervisor is None]
    lines.append(f"正在运行的 agy 会话 {len(sessions)} 个，其中 {len(uncovered)} 个未受监管:")
    for session in sessions:
        state = (
            "✗ 未监管，额度用尽时不会自动切换"
            if session.supervisor is None
            else f"✓ 受 agy-auto (pid {session.supervisor}) 监管"
        )
        lines.append(f"  pid {session.pid}  {session.tty}  {state}")
    if uncovered:
        lines.append(_REOPEN_HINT)
    return "\n".join(lines)


def _live_processes() -> dict[int, Process]:
    if sys.platform == "win32":
        return {
            row.pid: Process(row.pid, row.ppid, row.tty, row.argv)
            for row in _platform.ps_status_rows(_PS_TIMEOUT_SECONDS).values()
        }
    table = subprocess.run(
        _PS_COMMAND,
        capture_output=True,
        text=True,
        timeout=_PS_TIMEOUT_SECONDS,
        check=True,
    ).stdout
    return parse_processes(table)


def run() -> int:
    try:
        processes = _live_processes()
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"agy-auto: 无法列出进程: {exc}", file=sys.stderr)
        return 1
    sessions = find_sessions(processes)
    print(render(sessions, load_rotation_groups(), hooks.problem(skills_dir=CLI_SKILLS_DIR)))
    return 0
