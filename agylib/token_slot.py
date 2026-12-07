"""CLI active file token storage and login payload helpers, physically isolated from IDE Keychain.

[INPUT]
- agylib.errors::AccountError (POS: 面向用户的错误)
- agylib.paths::CLI_OAUTH_TOKEN_FILE, KEYRING_UNAVAILABLE_MARKER (POS: 文件路径常量)
[OUTPUT]
- Login / SlotBackend: 登录载荷里的邮箱、登录方式与刷新令牌；活跃登录存储的读写清除接口
- FileTokenSlot / MemoryTokenSlot: 0600 文件活跃槽位；测试用的内存槽位
- decode_login_payload / parse_login / email_of / token_signature: 解码登录载荷，取出登录信息、
  邮箱与令牌新旧签名
- format_file_slot / format_backup_payload: 把登录载荷编码成 agy 直接读取的槽位文本与备份凭据文本
- ensure_keyring_bypass_marker / remove_keyring_bypass_marker: 写入或移除防钥匙串弹窗标记
- AccountError: 账号与凭据槽位错误（转出自 errors）
[POS] 独立 CLI 文件槽位存储。把命令行活跃登录凭据隔离到 `antigravity-oauth-token`（权限 0600），
      并自动维护防钥匙串弹窗标记与令牌刷新回收解析，绝不写入系统钥匙串活跃槽位。
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agylib.errors import AccountError as AccountError
from agylib.paths import CLI_OAUTH_TOKEN_FILE, KEYRING_UNAVAILABLE_MARKER

_KEYRING_PREFIX = "go-keyring-base64:"
_NOT_SAVED = "登录信息写完后再读出来不一样，已放弃，请再试一次"
_DAMAGED_LOGIN = "保存的登录信息损坏了，请重新登录这个账号"
_FILE_WRITE_FAILED = "没能写入命令行登录信息，请检查主目录磁盘空间和文件权限"
_MARKER_HORIZON_SECONDS = 10 * 365 * 24 * 3600
_MARKER_MIN_REMAINING_SECONDS = 365 * 24 * 3600


@dataclass(frozen=True)
class Login:
    """Account email, sign-in method, and OAuth refresh token inside a login payload."""

    email: str
    auth_method: str
    refresh_token: str = ""


class SlotBackend(Protocol):
    """Active login storage backing `agy` CLI sessions."""

    def read(self) -> str | None: ...

    def write(self, raw: str) -> str: ...

    def clear(self) -> None: ...


def decode_login_payload(raw: str) -> dict[str, object]:
    """Decode either a raw JSON object string or `go-keyring-base64:...` payload."""
    body = raw.strip()
    if body.startswith("{"):
        try:
            payload: object = json.loads(body)
        except ValueError as exc:
            raise AccountError(_DAMAGED_LOGIN, f"login is not valid JSON: {exc}") from exc
    else:
        b64 = body.removeprefix(_KEYRING_PREFIX)
        try:
            payload = json.loads(base64.b64decode(b64))
        except (ValueError, UnicodeDecodeError) as exc:
            raise AccountError(_DAMAGED_LOGIN, f"login is not base64 JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise AccountError(_DAMAGED_LOGIN, "login is not a JSON object")
    return {str(key): value for key, value in payload.items()}


def parse_login(raw: str) -> Login:
    """Extract normalized account email, auth method, and refresh token from a login payload."""
    payload = decode_login_payload(raw)
    email = payload.get("id_token_email")
    method = payload.get("auth_method")
    token = payload.get("token")
    refresh = token.get("refresh_token") if isinstance(token, dict) else None
    return Login(
        email.strip() if isinstance(email, str) and email.strip() else "unknown",
        method.strip() if isinstance(method, str) else "",
        refresh.strip() if isinstance(refresh, str) else "",
    )


def email_of(raw: str) -> str:
    """Account email carried inside a stored login payload."""
    return parse_login(raw).email


def format_file_slot(raw: str) -> str:
    """Encode a login payload as compact UTF-8 JSON accepted directly by `agy` CLI."""
    payload = decode_login_payload(raw)
    method = payload.get("auth_method")
    if not isinstance(method, str) or not method.strip() or method.strip() == "oauth":
        payload["auth_method"] = "consumer"
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def format_backup_payload(raw: str) -> str:
    """Encode a login payload for the backup credential store on the host platform."""
    compact = json.dumps(decode_login_payload(raw), separators=(",", ":"), ensure_ascii=False)
    if sys.platform == "win32":
        return compact
    return _KEYRING_PREFIX + base64.b64encode(compact.encode("utf-8")).decode("ascii")


def token_signature(raw: str) -> tuple[str, str, str]:
    """Return `(refresh_token, access_token, expiry)` for comparing credential freshness."""
    payload = decode_login_payload(raw)
    token = payload.get("token")
    if not isinstance(token, dict):
        return ("", "", "")
    rt = token.get("refresh_token")
    at = token.get("access_token")
    exp = token.get("expiry")
    return (
        rt.strip() if isinstance(rt, str) else "",
        at.strip() if isinstance(at, str) else "",
        exp.strip() if isinstance(exp, str) else "",
    )


def ensure_keyring_bypass_marker(marker_path: Path = KEYRING_UNAVAILABLE_MARKER) -> None:
    """Write or refresh `cache/antigravity-keyring-unavailable` with a far-future mtime."""
    now = time.time()
    try:
        if (
            marker_path.is_file()
            and marker_path.stat().st_mtime >= now + _MARKER_MIN_REMAINING_SECONDS
        ):
            return
    except OSError:
        pass
    try:
        marker_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        marker_path.touch()
        with contextlib.suppress(OSError):
            marker_path.chmod(0o600)
        future = now + _MARKER_HORIZON_SECONDS
        with contextlib.suppress(OSError):
            os.utime(marker_path, (future, future))
    except OSError:
        # Failure to write the cache marker does not abort CLI invocation because
        # spawned processes also receive AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1.
        return


def remove_keyring_bypass_marker(marker_path: Path = KEYRING_UNAVAILABLE_MARKER) -> None:
    """Remove the keyring bypass marker if present."""
    with contextlib.suppress(OSError):
        marker_path.unlink(missing_ok=True)


def _atomic_write_private_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 `content` to `path` with owner-only permissions (0600)."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.suppress(OSError):
        path.parent.chmod(0o700)
    fd, staged_name = tempfile.mkstemp(dir=path.parent, prefix=".agy-tok-", suffix=".tmp")
    staged = Path(staged_name)
    try:
        with contextlib.suppress(OSError):
            staged.chmod(0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        staged.replace(path)
        with contextlib.suppress(OSError):
            path.chmod(0o600)
    except OSError as exc:
        with contextlib.suppress(OSError):
            staged.unlink(missing_ok=True)
        raise AccountError(_FILE_WRITE_FAILED, f"writing {path} failed: {exc}") from exc


class FileTokenSlot:
    """Atomic 0600 file-based active slot (`~/.gemini/antigravity-cli/antigravity-oauth-token`)."""

    def __init__(
        self,
        path: Path = CLI_OAUTH_TOKEN_FILE,
        *,
        marker_path: Path | None = None,
        migrate_once: Callable[[], str | None] | None = None,
        migrated_flag: Path | None = None,
        lock_fn: Callable[[], contextlib.AbstractContextManager[None]] | None = None,
    ) -> None:
        self.path = path
        self._marker_path = marker_path
        self._migrate_once = migrate_once
        self._migrated_flag = migrated_flag
        self._lock_fn = lock_fn
        self._migrated = False

    def _mark_migrated(self) -> None:
        self._migrated = True
        if self._migrated_flag is not None and not self._migrated_flag.exists():
            with contextlib.suppress(OSError):
                self._migrated_flag.parent.mkdir(parents=True, exist_ok=True)
                self._migrated_flag.touch()

    def _migration_done(self) -> bool:
        return self._migrated or (self._migrated_flag is not None and self._migrated_flag.exists())

    def _read_unlocked(self) -> str:
        try:
            return self.path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return ""
        except OSError as exc:
            raise AccountError(_DAMAGED_LOGIN, f"reading {self.path} failed: {exc}") from exc

    def read(self) -> str | None:
        raw = self._read_unlocked()
        if raw:
            self._mark_migrated()
            return raw
        if self._migration_done() or self._migrate_once is None:
            return None
        lock_ctx = self._lock_fn() if self._lock_fn is not None else contextlib.nullcontext()
        with lock_ctx:
            raw = self._read_unlocked()
            if raw:
                self._mark_migrated()
                return raw
            if self._migration_done():
                return None
            seeded = self._migrate_once()
            if seeded:
                return self.write(seeded)
            self._mark_migrated()
        return None

    def write(self, raw: str) -> str:
        normalized = format_file_slot(raw)
        if self._marker_path is not None:
            ensure_keyring_bypass_marker(self._marker_path)
        _atomic_write_private_text(self.path, normalized)
        self._mark_migrated()
        verified = self.read()
        if verified != normalized:
            raise AccountError(_NOT_SAVED, "the CLI login file differs right after writing")
        return normalized

    def clear(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError as exc:
            raise AccountError(_FILE_WRITE_FAILED, f"clearing {self.path} failed: {exc}") from exc
        self._mark_migrated()
        if self.path.exists():
            raise AccountError(
                _NOT_SAVED, "the CLI login file is still present right after clearing"
            )


class MemoryTokenSlot:
    """In-memory active slot for unit tests that only inject a Keychain double."""

    def __init__(self, initial: str | None = None) -> None:
        self._value: str | None = format_file_slot(initial) if initial else None

    def read(self) -> str | None:
        return self._value

    def write(self, raw: str) -> str:
        self._value = format_file_slot(raw)
        return self._value

    def clear(self) -> None:
        self._value = None
