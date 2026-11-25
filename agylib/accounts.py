"""The keychain slot agy reads, the per-account backups, and the lock around both.

agy stores one active login at a time under service `gemini`, account `antigravity`
(on macOS via `go-keyring-base64:...` JSON, on Windows via raw UTF-8 JSON).
Account backups are kept in `gemini-agy-backup` keyed by email.

[INPUT]
- agylib._platform (POS: 平台凭据与文件锁)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::ACCOUNTS_FILE, LOCK_FILE, MANUAL_ONLY_FILE (POS: 文件路径常量)
[OUTPUT]
- AccountStore / Keychain / MacKeychain / WinCredKeychain / AccountError / RotationPool / Login
- email_of / parse_login / load_accounts / load_rotation_pool / slot constants
[POS] 钥匙串槽位与账号仓库。读写当前 agy 槽位与按账号保存的备份，提供跨进程互斥与交互优先门闩。
"""

from __future__ import annotations

import base64
import binascii
import json
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from agylib._platform import DefaultFileLock, DefaultKeychain, FileLockBackend, Keychain
from agylib._platform.darwin import MacKeychain
from agylib._platform.win32_cred import WinCredKeychain
from agylib.errors import UserFacingError
from agylib.paths import ACCOUNTS_FILE, LOCK_FILE, MANUAL_ONLY_FILE

SLOT_SERVICE = "gemini"
SLOT_ACCOUNT = "antigravity"
BACKUP_SERVICE = "gemini-agy-backup"

LOCK_TIMEOUT_SECONDS = 30.0
_LOCK_POLL_SECONDS = 0.05
_KEYRING_PREFIX = "go-keyring-base64:"
_NOT_SAVED = "登录信息写完后再读出来不一样，已放弃，请再试一次"
_DAMAGED_LOGIN = "保存的登录信息损坏了，请重新登录这个账号"

__all__ = [
    "BACKUP_SERVICE",
    "LOCK_TIMEOUT_SECONDS",
    "SLOT_ACCOUNT",
    "SLOT_SERVICE",
    "AccountError",
    "AccountStore",
    "Keychain",
    "Login",
    "MacKeychain",
    "RotationPool",
    "WinCredKeychain",
    "email_of",
    "load_accounts",
    "load_rotation_pool",
    "parse_login",
]

# Keep backward-compatible alias in type/runtime surface while defaulting by platform.
AccountError = UserFacingError


@dataclass(frozen=True)
class Login:
    """The identifying parts of a slot value."""

    email: str  # "unknown" when the token carries none
    auth_method: str  # how the account signed in, e.g. "consumer"; "" when absent
    refresh_token: str  # identifies one sign-in grant; "" when absent


def parse_login(raw: str) -> Login:
    trimmed = raw.strip()
    if trimmed.startswith("{"):
        try:
            payload: object = json.loads(trimmed)
        except ValueError as exc:
            raise AccountError(_DAMAGED_LOGIN, f"login is not valid JSON: {exc}") from exc
    else:
        body = trimmed.removeprefix(_KEYRING_PREFIX)
        try:
            payload = json.loads(base64.b64decode(body))
        except (binascii.Error, ValueError) as exc:
            raise AccountError(_DAMAGED_LOGIN, f"login is not base64 JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise AccountError(_DAMAGED_LOGIN, "login is not a JSON object")
    email = payload.get("id_token_email")
    method = payload.get("auth_method")
    token = payload.get("token")
    refresh = token.get("refresh_token") if isinstance(token, dict) else None
    return Login(
        email if isinstance(email, str) and email else "unknown",
        method if isinstance(method, str) else "",
        refresh if isinstance(refresh, str) else "",
    )


def email_of(raw: str) -> str:
    """Account e-mail inside a slot value ("unknown" when the token carries none)."""
    return parse_login(raw).email


def load_accounts(path: Path = ACCOUNTS_FILE) -> list[str]:
    """E-mails from the accounts file (one per line, blank lines ignored)."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [line.strip() for line in lines if line.strip()]


@dataclass(frozen=True)
class RotationPool:
    accounts: list[str]  # taken in turns as each one runs out of quota
    manual_only: frozenset[str]  # used only when chosen by hand


def load_rotation_pool(
    accounts_file: Path = ACCOUNTS_FILE, manual_only_file: Path = MANUAL_ONLY_FILE
) -> RotationPool:
    """The accounts automatic switching may use, and those it must leave alone."""
    manual_only = frozenset(load_accounts(manual_only_file))
    accounts = [email for email in load_accounts(accounts_file) if email not in manual_only]
    return RotationPool(accounts, manual_only)


def _normalize_for_slot(raw: str) -> str:
    """Convert slot payload between `go-keyring-base64:` and native wire encoding if needed."""
    stripped = raw.strip()
    if sys.platform == "win32" and stripped.startswith(_KEYRING_PREFIX):
        try:
            return base64.b64decode(stripped.removeprefix(_KEYRING_PREFIX)).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return raw
    return raw


class AccountStore:
    """Reads and writes the live slot and the per-account backups.

    Not thread-safe. Writers must hold `locked()`; nesting it is a no-op.
    """

    def __init__(
        self,
        keychain: Keychain | None = None,
        lock_path: Path = LOCK_FILE,
        lock_backend: FileLockBackend | None = None,
    ) -> None:
        self._keychain: Keychain = keychain or DefaultKeychain()
        self._lock_path = lock_path
        self._gate_path = lock_path.with_suffix(".gate")
        self._lock_backend: FileLockBackend = lock_backend or DefaultFileLock()
        self._held = False

    @contextmanager
    def locked(
        self,
        timeout: float = LOCK_TIMEOUT_SECONDS,
        on_wait: Callable[[], None] | None = None,
        *,
        background: bool = False,
    ) -> Iterator[None]:
        """Exclusive cross-process lock; the OS drops it if the holder dies."""
        if self._held:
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
            self._held = True
            try:
                yield
            finally:
                self._held = False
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
        return self._keychain.read(SLOT_SERVICE, SLOT_ACCOUNT)

    def current_email(self) -> str | None:
        raw = self.slot_raw()
        return email_of(raw) if raw else None

    def backup_raw(self, email: str) -> str | None:
        return self._keychain.read(BACKUP_SERVICE, email)

    def write_slot(self, raw: str) -> None:
        if not self._held:
            raise RuntimeError("write_slot requires the slot lock")
        normalized = _normalize_for_slot(raw)
        self._keychain.write(SLOT_SERVICE, SLOT_ACCOUNT, normalized)
        if self.slot_raw() != normalized:
            raise AccountError(_NOT_SAVED, "the slot differs from what was written")

    def clear_slot(self) -> None:
        """Sign agy out, so its next start asks for a fresh login."""
        if not self._held:
            raise RuntimeError("clear_slot requires the slot lock")
        self._keychain.delete(SLOT_SERVICE, SLOT_ACCOUNT)
        if self.slot_raw() is not None:
            raise AccountError(
                "没能清除当前的登录信息，请再试一次", "the slot still holds a login after clearing"
            )

    def write_backup(self, email: str, raw: str) -> None:
        normalized = _normalize_for_slot(raw)
        self._keychain.write(BACKUP_SERVICE, email, normalized)
        if self.backup_raw(email) != normalized:
            raise AccountError(_NOT_SAVED, "the backup differs from what was written")

    def delete_backup(self, email: str) -> None:
        self._keychain.delete(BACKUP_SERVICE, email)

    def activate(self, email: str) -> None:
        """Make `email`'s backup login the live one."""
        raw = self.backup_raw(email)
        if raw is None:
            raise AccountError(
                f"找不到 {email} 保存的登录信息，请在「账号管理」里重新登录这个账号",
                f"no backup login for {email}",
            )
        self.write_slot(raw)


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
