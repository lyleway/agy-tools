"""POSIX pseudo-terminal subprocess helper used by interactive CLI flows.

[INPUT]
- agylib._platform.contracts::PtySession (POS: 伪终端会话接口)
[OUTPUT]
- PosixPtySession / spawn_pty / wait_fd_readable: POSIX PTY 读写与安全终止
[POS] POSIX PTY 后端。通过 `pty.fork()` 拉起交互式进程（fork 到 exec 之间屏蔽调用方装的信号处理，
      子进程先复位再放行，提前收到的信号直接结束它），并在停止时先终止进程再关 fd 避免 XNU 阻塞。
"""

from __future__ import annotations

import contextlib
import os
import select
import signal
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from agylib._platform.contracts import PtySession

_PTY_POLL_SECONDS = 0.1


def wait_fd_readable(fd: int, timeout: float) -> bool:
    """Wait briefly until `fd` is readable or closed, avoiding blocking across cancellation."""
    if sys.platform == "win32":
        return True
    try:
        ready, _, _ = select.select([fd], [], [], timeout)
    except (OSError, ValueError):
        return True
    return bool(ready)


class PosixPtySession(PtySession):
    """Interactive child running under `pty.fork()`."""

    def __init__(self, pid: int, master_fd: int) -> None:
        self._pid = pid
        self._master_fd = master_fd
        self._closed = False

    def read(self, size: int = 4096) -> bytes:
        while not self._closed:
            if not wait_fd_readable(self._master_fd, _PTY_POLL_SECONDS):
                continue
            try:
                return os.read(self._master_fd, size)
            except OSError:
                return b""
        return b""

    def write(self, data: bytes) -> None:
        os.write(self._master_fd, data)

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            with contextlib.suppress(OSError):
                os.close(self._master_fd)

    def stop(self, grace_seconds: float) -> None:
        # Terminate child before closing master_fd: XNU close() blocks on concurrent os.read().
        if sys.platform != "win32":
            _signal_group(self._pid, signal.SIGTERM)
            deadline = time.monotonic() + grace_seconds
            while not _reaped(self._pid) and time.monotonic() < deadline:
                time.sleep(0.05)
            _signal_group(self._pid, signal.SIGKILL)
            with contextlib.suppress(ChildProcessError):
                os.waitpid(self._pid, 0)
        self.close()


def _reaped(pid: int) -> bool:
    if sys.platform == "win32":
        return True
    try:
        done, _status = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return True
    return done == pid


def _signal_group(pid: int, signum: int) -> None:
    if sys.platform == "win32":
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signum)


def _handled_signals() -> list[signal.Signals]:
    return [sig for sig in signal.valid_signals() if callable(signal.getsignal(sig))]


def spawn_pty(binary: Path, argv: Sequence[str], env: Mapping[str, str]) -> PtySession:
    if sys.platform == "win32":
        raise RuntimeError("PosixPtySession is only available on POSIX")
    import pty

    # The child starts as a copy of this process, Python handlers included. A signal reaching it
    # before exec would run such a handler on a copy of the caller's stack (`exit_on_termination`
    # raises SystemExit, which then runs the caller's cleanups against what the parent still
    # uses). So the handled signals stay blocked until the child has the default action back.
    handled = _handled_signals()
    mask_before = signal.pthread_sigmask(signal.SIG_BLOCK, handled)
    try:
        pid, master = pty.fork()
        if pid == 0:  # pragma: no cover - child image is replaced immediately
            try:
                for sig in handled:
                    signal.signal(sig, signal.SIG_DFL)
                signal.pthread_sigmask(signal.SIG_SETMASK, mask_before)
                os.execve(binary, list(argv), dict(env))
            finally:
                os._exit(127)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, mask_before)
    return PosixPtySession(pid, master)
