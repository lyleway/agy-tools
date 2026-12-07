"""One private gemini dir per account, where `agy usage` runs as that account.

agy refreshes the login it finds there in place, so a home outlives its probes: the next probe
starts with a valid access token instead of refreshing again, which is the step that fails most
on a bad network. No session slot is involved, and only one process at a time runs agy in a home.

[INPUT]
- agylib._platform::DefaultFileLock, FileLockBackend (POS: 平台分发入口)
- agylib.errors::AccountError, ProbeCancelledError (POS: 面向用户的错误)
- agylib.paths::INSTALLATION_ID_FILE, PROBE_HOMES_DIR (POS: 文件路径常量)
- agylib.token_slot::FileTokenSlot, token_signature (POS: 独立 CLI 文件槽位存储)
[OUTPUT]
- ProbeHome: 一个账号的私有 agy 配置目录（备好登录、互斥运行、清除）
[POS] 探测专用配置目录。每个账号一个，登录由 agy 自己续期，探测之间复用，互不占用会话槽位。
"""

from __future__ import annotations

import contextlib
import hashlib
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from agylib._platform import DefaultFileLock, FileLockBackend
from agylib.errors import AccountError, ProbeCancelledError
from agylib.paths import INSTALLATION_ID_FILE, PROBE_HOMES_DIR
from agylib.token_slot import FileTokenSlot, token_signature

# Longer than a probe (login refresh, usage and model list) plus its retry.
LOCK_TIMEOUT_SECONDS = 240.0
_LOCK_POLL_SECONDS = 0.1
_CLI_SUBDIR = "antigravity-cli"
_TOKEN_NAME = "antigravity-oauth-token"
_LOCK_NAME = ".probe.lock"
_BUSY = "另一个 agy 工具正在查询这个账号，等了很久还没有结束，请稍后再试"


def _folder_name(email: str) -> str:
    """A name that is safe on every file system and never reveals the address."""
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:16]


class ProbeHome:
    """The private gemini dir of `email`."""

    def __init__(
        self,
        email: str,
        root: Path = PROBE_HOMES_DIR,
        *,
        lock_backend: FileLockBackend | None = None,
    ) -> None:
        self.path = root / _folder_name(email)
        self._lock_backend: FileLockBackend = lock_backend or DefaultFileLock()
        self._token = FileTokenSlot(self.path / _CLI_SUBDIR / _TOKEN_NAME)

    def prepare(self, login_raw: str) -> None:
        """Make agy run here as the account behind `login_raw`.

        The login is written only when it is missing or belongs to another sign-in: agy's own
        refreshed copy is newer than a backup and must not be overwritten with it.
        """
        self._ensure_dir()
        self._share_installation_id()
        wanted = token_signature(login_raw)[0]
        try:
            current = self._token.read()
            held = token_signature(current)[0] if current else None
        except AccountError:
            held = None  # a damaged file is replaced like a missing one
        if held != wanted:
            self._token.write(login_raw)

    def _ensure_dir(self) -> None:
        """The home itself, readable by its owner only: it holds a copy of a login."""
        self.path.mkdir(parents=True, exist_ok=True, mode=0o700)
        with contextlib.suppress(OSError):
            self.path.chmod(0o700)

    def _share_installation_id(self) -> None:
        """Present the installation the user really has, not a new one per account."""
        target = self.path / _CLI_SUBDIR / INSTALLATION_ID_FILE.name
        if target.exists():
            return
        with contextlib.suppress(OSError):
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copyfile(INSTALLATION_ID_FILE, target)

    @contextmanager
    def exclusive(
        self, on_wait: Callable[[], None] | None = None, cancel: threading.Event | None = None
    ) -> Iterator[None]:
        """Hold the home against other processes; the OS drops the lock if the holder dies.

        Raises ProbeCancelledError as soon as `cancel` is set while waiting.
        """
        self._ensure_dir()
        with (self.path / _LOCK_NAME).open("a") as handle:
            deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
            notified = False
            while not self._lock_backend.try_lock(handle, exclusive=True):
                if not notified and on_wait is not None:
                    notified = True
                    on_wait()
                if cancel is not None and cancel.is_set():
                    raise ProbeCancelledError
                if time.monotonic() >= deadline:
                    raise AccountError(_BUSY, f"timed out waiting for the probe lock {self.path}")
                time.sleep(_LOCK_POLL_SECONDS)
            try:
                yield
            finally:
                self._lock_backend.unlock(handle)

    def discard(self) -> None:
        """Delete the home together with the login copy it holds."""
        shutil.rmtree(self.path, ignore_errors=True)
