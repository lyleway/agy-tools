"""macOS / POSIX process-tree inspection, child reaping, and signal probing helpers.

[INPUT]
- agylib._platform.contracts::ProcessRow (POS: 平台契约)
[OUTPUT]
- descendants / detached_children / live_pids: 一个进程的全部后代、脱离其进程组的直接子进程、
  仍存活的进程
- reap: 请求一批进程退出，宽限期后仍在的强制结束
- ps_status_rows / ps_ancestor_row / has_tty: 进程表与单个进程的父进程、终端、命令行；是否有控制终端
- RunCommand: 进程表查询所用命令执行器的类型
[POS] macOS 进程树后端。封装基于 `ps` 与 `os.killpg` 的进程查询、孤儿探测与优雅清理。
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Literal, Protocol

from agylib._platform.contracts import ProcessRow

_POLL_SECONDS = 0.05
_NO_TERMINAL = "??"
_START_TIME_FIELDS = 5


class RunCommand(Protocol):
    """The part of `subprocess.run` the `ps` queries rely on: argv in, captured text out."""

    def __call__(
        self,
        args: list[str],
        /,
        *,
        capture_output: bool,
        text: Literal[True],
        check: bool,
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]: ...


def _live_ps_rows(
    run_cmd: RunCommand,
) -> list[tuple[int, int, int]]:
    try:
        table = run_cmd(
            ["ps", "-xo", "pid=,ppid=,pgid=,stat="],
            capture_output=True,
            text=True,
            check=False,
            timeout=15.0,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows: list[tuple[int, int, int]] = []
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 4 or not all(field.isdigit() for field in fields[:3]):
            continue
        if not fields[3].startswith("Z"):
            rows.append((int(fields[0]), int(fields[1]), int(fields[2])))
    return rows


def descendants(root: int, *, run_cmd: RunCommand = subprocess.run) -> list[int]:
    try:
        table = run_cmd(
            ["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return []
    children: dict[int, list[int]] = defaultdict(list)
    for line in table.splitlines():
        fields = line.split()
        if len(fields) == 2 and all(field.isdigit() for field in fields):
            children[int(fields[1])].append(int(fields[0]))
    found: list[int] = []
    frontier = [root]
    while frontier:
        frontier = [child for parent in frontier for child in children.get(parent, [])]
        found.extend(frontier)
    return found[::-1]


def detached_children(parent: int, *, run_cmd: RunCommand = subprocess.run) -> set[int]:
    if sys.platform == "win32":
        return set()
    try:
        parent_pgid = os.getpgid(parent)
    except OSError:
        return set()
    return {
        pid for pid, ppid, pgid in _live_ps_rows(run_cmd) if ppid == parent and pgid != parent_pgid
    }


def _ps_alive_pids(pids: list[int], run_cmd: RunCommand) -> set[int]:
    try:
        table = run_cmd(
            ["ps", "-o", "pid=,stat=", "-p", ",".join(str(pid) for pid in pids)],
            capture_output=True,
            text=True,
            check=False,
            timeout=5.0,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    alive: set[int] = set()
    for line in table.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0].isdigit() and not fields[1].startswith("Z"):
            alive.add(int(fields[0]))
    return alive


def live_pids(
    pids: Iterable[int],
    *,
    run_cmd: RunCommand = subprocess.run,
) -> set[int]:
    wanted = [pid for pid in dict.fromkeys(pids) if pid > 0 and _alive(pid)]
    if not wanted:
        return set()
    if sys.platform == "win32":
        return set(wanted)
    return _ps_alive_pids(wanted, run_cmd)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True
    return True


def _signal(pid: int, signum: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signum)


def reap(pids: Iterable[int], grace_seconds: float) -> None:
    if sys.platform == "win32":
        return
    alive = [pid for pid in pids if _alive(pid)]
    for pid in alive:
        _signal(pid, signal.SIGTERM)
    deadline = time.monotonic() + grace_seconds
    while alive and time.monotonic() < deadline:
        time.sleep(_POLL_SECONDS)
        alive = [pid for pid in alive if _alive(pid)]
    for pid in alive:
        _signal(pid, signal.SIGKILL)


def ps_status_rows(
    timeout: float, *, run_cmd: RunCommand = subprocess.run
) -> dict[int, ProcessRow]:
    table = run_cmd(
        ["ps", "-axo", "pid=,ppid=,tty=,command="],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
    ).stdout
    rows: dict[int, ProcessRow] = {}
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 4 or not (fields[0].isdigit() and fields[1].isdigit()):
            continue
        pid = int(fields[0])
        rows[pid] = ProcessRow(pid, int(fields[1]), fields[2], "", tuple(fields[3:]))
    return rows


def ps_ancestor_row(
    pid: int,
    timeout: float,
    *,
    run_cmd: RunCommand = subprocess.run,
) -> ProcessRow | None:
    try:
        listing = run_cmd(
            ["ps", "-o", "ppid=,tty=,lstart=,command=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    fields = listing.split()
    command_at = 2 + _START_TIME_FIELDS
    if len(fields) <= command_at or not fields[0].isdigit():
        return None
    return ProcessRow(
        pid=pid,
        ppid=int(fields[0]),
        tty=fields[1],
        started=" ".join(fields[2:command_at]),
        argv=tuple(fields[command_at:]),
    )


def has_tty(tty: str) -> bool:
    return tty != _NO_TERMINAL
