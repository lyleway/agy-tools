"""Isolated CLI active file slot, encrypted per-account Keychain backups, and cross-process lock.

`agy` CLI sessions authenticate through `~/.gemini/antigravity-cli/antigravity-oauth-token`
(isolated from OS Keychain `gemini/antigravity` owned by Antigravity IDE). Per-account backups
live in OS Keychain / Credential Manager service `gemini-agy-backup` keyed by email.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib._platform.darwin::MacKeychain (POS: macOS 平台后端)
- agylib._platform.win32_cred::WinCredKeychain (POS: Windows 凭据后端)
- agylib.app_login::APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE (POS: app 登录)
- agylib.paths::ACCOUNTS_FILE, CLI_OAUTH_TOKEN_FILE, KEYRING_UNAVAILABLE_MARKER, LOCK_FILE
  (POS: 文件路径常量)
- agylib.token_slot (POS: 独立 CLI 文件槽位存储)
[OUTPUT]
- AccountStore: 活跃文件槽位、各账号备份凭据与跨进程互斥的统一入口
- load_accounts / listed_as / email_of / parse_login: 读取账号名单；名单里某邮箱的写法；
  从登录载荷读出邮箱与登录信息
- BACKUP_SERVICE / LOCK_TIMEOUT_SECONDS: 备份凭据的钥匙串服务名；取得跨进程互斥的默认等待秒数
- Login / AccountError: 登录信息结构与账号凭据错误（转出自 token_slot）
- SlotBackend / FileTokenSlot / MemoryTokenSlot: 活跃槽位的存储接口及其文件、内存实现
  （转出自 token_slot）
- Keychain / MacKeychain / WinCredKeychain: 备份凭据的钥匙串接口及其 macOS、Windows 实现（转出）
[POS] 账号与槽位仓库。管理独立 CLI 文件活跃槽位与按账号保存的备份凭据，自动回收刷新后的令牌，
      并提供跨进程互斥与交互优先门闩。
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import IO

from agylib._platform import DefaultFileLock, DefaultKeychain, FileLockBackend, Keychain
from agylib._platform.darwin import MacKeychain
from agylib._platform.win32_cred import WinCredKeychain
from agylib.app_login import APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE
from agylib.paths import (
    ACCOUNTS_FILE,
    CLI_MIGRATED_FLAG,
    CLI_OAUTH_TOKEN_FILE,
    KEYRING_UNAVAILABLE_MARKER,
    LOCK_FILE,
)
from agylib.token_slot import (
    AccountError,
    FileTokenSlot,
    Login,
    MemoryTokenSlot,
    SlotBackend,
    email_of,
    format_backup_payload,
    parse_login,
    token_signature,
)

BACKUP_SERVICE = "gemini-agy-backup"

LOCK_TIMEOUT_SECONDS = 30.0
_LOCK_POLL_SECONDS = 0.05
_NOT_SAVED = "登录信息写完后再读出来不一样，已放弃，请再试一次"

__all__ = [
    "BACKUP_SERVICE",
    "LOCK_TIMEOUT_SECONDS",
    "AccountError",
    "AccountStore",
    "FileTokenSlot",
    "Keychain",
    "Login",
    "MacKeychain",
    "MemoryTokenSlot",
    "SlotBackend",
    "WinCredKeychain",
    "email_of",
    "listed_as",
    "load_accounts",
    "parse_login",
]


def load_accounts(path: Path = ACCOUNTS_FILE) -> list[str]:
    """E-mails from the accounts file (one per line, blank lines ignored)."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [line.strip() for line in lines if line.strip()]


def listed_as(accounts: Iterable[str], email: str) -> str | None:
    """`email` as `accounts` spells it, whatever its letter case; None for one not among them."""
    wanted = email.lower()
    return next((listed for listed in accounts if listed.lower() == wanted), None)


class AccountStore:
    """Reads and writes the isolated CLI file slot and per-account Keychain backups.

    Not thread-safe. Writers modifying the active slot must hold `locked()`; nesting is a no-op.
    """

    def __init__(
        self,
        keychain: Keychain | None = None,
        lock_path: Path = LOCK_FILE,
        lock_backend: FileLockBackend | None = None,
        *,
        slot: SlotBackend | None = None,
        slot_path: Path | None = None,
        accounts_file: Path = ACCOUNTS_FILE,
    ) -> None:
        self._keychain: Keychain = keychain or DefaultKeychain()
        self._lock_path = lock_path
        self._gate_path = lock_path.with_suffix(".gate")
        self._lock_backend: FileLockBackend = lock_backend or DefaultFileLock()
        self._accounts_file = accounts_file
        self._lock_state = threading.local()
        if slot is not None:
            self._slot: SlotBackend = slot
        elif slot_path is not None:
            self._slot = FileTokenSlot(slot_path)
        elif keychain is not None:
            self._slot = (
                MemoryTokenSlot()
                if lock_path == LOCK_FILE
                else FileTokenSlot(lock_path.parent / "antigravity-oauth-token")
            )
        else:
            self._slot = FileTokenSlot(
                CLI_OAUTH_TOKEN_FILE,
                marker_path=KEYRING_UNAVAILABLE_MARKER,
                migrate_once=self._migrate_initial_slot,
                migrated_flag=CLI_MIGRATED_FLAG,
                lock_fn=self.locked,
            )

    def _is_held(self) -> bool:
        return bool(getattr(self._lock_state, "held", False))

    def _migrate_initial_slot(self) -> str | None:
        """Seed the CLI file slot on first run from the app login, else the first roster backup.

        The IDE Keychain is read only, never written.
        """
        with contextlib.suppress(AccountError):
            legacy = self._keychain.read(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)
            if legacy:
                return legacy
        for email in load_accounts(self._accounts_file):
            with contextlib.suppress(AccountError):
                if (backup := self.backup_raw(email)) is not None:
                    return backup
        return None

    @contextmanager
    def locked(
        self,
        timeout: float = LOCK_TIMEOUT_SECONDS,
        on_wait: Callable[[], None] | None = None,
        *,
        background: bool = False,
    ) -> Iterator[None]:
        """Exclusive cross-process lock; the OS drops it if the holder dies."""
        if self._is_held():
            yield
            return
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock_path.open("a") as handle, self._gate_path.open("a") as gate:
            deadline = time.monotonic() + timeout
            if background:
                _wait_for(
                    lambda: _try_background(self._lock_backend, handle, gate), deadline, on_wait
                )
            else:
                _acquire_interactive(self._lock_backend, handle, gate, deadline, on_wait)
            self._lock_state.held = True
            try:
                yield
            finally:
                self._lock_state.held = False
                self._lock_backend.unlock(handle)

    def contended(self) -> bool:
        """Whether an interactive caller is waiting for the lock."""
        self._gate_path.parent.mkdir(parents=True, exist_ok=True)
        with self._gate_path.open("a") as gate:
            if not self._lock_backend.try_lock(gate, exclusive=False):
                return True
            self._lock_backend.unlock(gate)
            return False

    def slot_raw(self) -> str | None:
        return self._slot.read()

    def current_email(self) -> str | None:
        raw = self.slot_raw()
        return email_of(raw) if raw else None

    def backup_raw(self, email: str) -> str | None:
        return self._keychain.read(BACKUP_SERVICE, email)

    def harvest_slot(self) -> bool:
        """Sync any in-place token refresh from the active CLI file back to Keychain backup."""
        raw = self._slot.read()
        if not raw:
            return False
        return self._harvest_raw(raw)

    def _harvest_raw(self, raw: str) -> bool:
        try:
            login = parse_login(raw)
            live_rt, live_at, live_exp = token_signature(raw)
        except AccountError:
            return False
        live_ts = _parse_expiry_ts(live_exp)
        if login.email == "unknown" or not live_at or live_ts is None:
            return False
        try:
            backup = self.backup_raw(login.email)
        except AccountError:
            return False
        if backup is None:
            return False
        try:
            old_rt, old_at, old_exp = token_signature(backup)
        except AccountError:
            old_rt, old_at, old_exp = ("", "", "")
        if old_rt and live_rt and live_rt != old_rt:
            return False
        if (live_rt, live_at, live_exp) == (old_rt, old_at, old_exp):
            return False
        old_ts = _parse_expiry_ts(old_exp)
        if old_ts is not None and live_ts <= old_ts:
            return False
        with contextlib.suppress(AccountError):
            self.write_backup(login.email, raw)
            return True
        return False

    def write_slot(self, raw: str) -> None:
        if not self._is_held():
            raise RuntimeError("write_slot requires the slot lock")
        current = self._slot.read()
        if current:
            self._harvest_raw(current)
        self._slot.write(raw)

    def clear_slot(self) -> None:
        """Sign CLI out (file slot only), preserving any in-place refreshed backup first."""
        if not self._is_held():
            raise RuntimeError("clear_slot requires the slot lock")
        current = self._slot.read()
        if current:
            self._harvest_raw(current)
        self._slot.clear()

    def write_backup(self, email: str, raw: str) -> None:
        normalized = format_backup_payload(raw)
        self._keychain.write(BACKUP_SERVICE, email, normalized)
        if self.backup_raw(email) != normalized:
            raise AccountError(_NOT_SAVED, "the backup differs from what was written")

    def delete_backup(self, email: str) -> None:
        self._keychain.delete(BACKUP_SERVICE, email)

    def activate(self, email: str) -> None:
        """Make `email`'s backup login the live CLI file login."""
        raw = self.backup_raw(email)
        if raw is None:
            raise AccountError(
                f"找不到 {email} 保存的登录信息，请在「账号管理」里重新登录这个账号",
                f"no backup login for {email}",
            )
        self.write_slot(raw)


def _parse_expiry_ts(expiry: str) -> float | None:
    if not expiry.strip():
        return None
    try:
        dt = datetime.fromisoformat(expiry.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _try_background(backend: FileLockBackend, handle: IO[str], gate: IO[str]) -> bool:
    """Take the lock unless an interactive caller is queued for it."""
    if not backend.try_lock(gate, exclusive=False):
        return False
    try:
        return backend.try_lock(handle, exclusive=True)
    finally:
        backend.unlock(gate)


def _acquire_interactive(
    backend: FileLockBackend,
    handle: IO[str],
    gate: IO[str],
    deadline: float,
    on_wait: Callable[[], None] | None,
) -> None:
    _wait_for(lambda: backend.try_lock(gate, exclusive=True), deadline, on_wait)
    try:
        _wait_for(lambda: backend.try_lock(handle, exclusive=True), deadline, on_wait)
    finally:
        backend.unlock(gate)


def _wait_for(
    attempt: Callable[[], bool], deadline: float, on_wait: Callable[[], None] | None
) -> None:
    notified = False
    while not attempt():
        if not notified and on_wait is not None:
            notified = True
            on_wait()
        if time.monotonic() >= deadline:
            raise AccountError(
                "另一个操作正在使用账号，等了很久还没有结束，请稍后再试",
                "timed out waiting for the slot lock",
            )
        time.sleep(_LOCK_POLL_SECONDS)
