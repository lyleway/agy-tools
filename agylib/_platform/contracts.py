"""Typed interfaces shared across macOS and Windows platform backends.

[INPUT] 无项目内依赖
[OUTPUT]
- Keychain / FileLockBackend / PtySession / AntigravityApp: 平台能力抽象协议
- AppPaths / HookCommands / ProcessRow: 跨平台路径、钩子命令与进程信息结构
[POS] 平台契约。统一封装钥匙串、文件锁、伪终端、进程树与 Antigravity 桌面应用进程控制等平台原语的
      类型签名。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol


class Keychain(Protocol):
    """Stores one per-account backup credential keyed by email."""

    def read(self, service: str, account: str) -> str | None: ...

    def write(self, service: str, account: str, secret: str) -> None: ...

    def delete(self, service: str, account: str) -> None: ...


class FileLockBackend(Protocol):
    """Cross-process file lock supporting shared and exclusive non-blocking locks."""

    def try_lock(self, handle: IO[str], *, exclusive: bool) -> bool: ...

    def unlock(self, handle: IO[str]) -> None: ...


class PtySession(Protocol):
    """Child process running inside an interactive pseudo-terminal."""

    def read(self, size: int = 4096) -> bytes: ...

    def write(self, data: bytes) -> None: ...

    def close(self) -> None: ...

    def stop(self, grace_seconds: float) -> None: ...


class AntigravityApp(Protocol):
    """The Antigravity desktop app as programs the system can run, end and start again."""

    def installed(self) -> bool:
        """Whether the system knows the app; raises OSError when it cannot tell."""

    def running(self) -> bool:
        """Whether any part of the app (windows, helpers, language server) is alive."""

    def process_ids(self) -> frozenset[int]:
        """Every live process of the app (main, helpers, language server); raises OSError."""

    def quit(self, timeout: float) -> bool:
        """Ask the app to quit and wait; True once no part of it is left.

        It is asked, never forced: an app still there after `timeout` is left to the user.
        """

    def open(self) -> None:
        """Start the app; raises OSError when the system refuses."""


@dataclass(frozen=True)
class AppPaths:
    sparkle_dir: Path
    agy_bin: Path
    hook_bin: Path
    guard_bin: Path
    real_gemini_dir: Path
    state_dir: Path
    runtime_temp_dir: Path | None = None


@dataclass(frozen=True)
class HookCommands:
    stop: str
    guard: str
    # Whether the guard hook answers the commands typed into a session, which is what makes
    # their skills worth installing.
    answers_commands: bool


@dataclass(frozen=True)
class ProcessRow:
    pid: int
    ppid: int
    tty: str
    started: str
    argv: tuple[str, ...]
