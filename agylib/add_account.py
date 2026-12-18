"""Adding an account: agy runs Google sign-in inside an isolated temporary `--gemini_dir`.

No active CLI slot is ever cleared or locked during browser authentication, so ongoing
sessions keep running uninterrupted. Once `agy` writes the temporary file token, the new
credential is stored in `gemini-agy-backup` and the active CLI slot is touched only if none
existed yet.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.accounts::AccountError, AccountStore, LOCK_TIMEOUT_SECONDS, parse_login
  (POS: 账号与槽位仓库)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::ACCOUNTS_FILE, AGY_BIN (POS: 文件路径常量)
- agylib.probe::install_open_stub, OAUTH_MARKER_ENV (POS: agy 探测运行)
- agylib.proxy::with_proxy (POS: 代理设置与注入)
- agylib.roster (POS: 账号名单编辑)
- agylib.termination::exit_on_termination (POS: 终止信号处理)
- agylib.token_slot::FileTokenSlot (POS: 独立 CLI 文件槽位存储)
[OUTPUT]
- AccountAdder: 在临时配置目录中驱动一次隔离登录并保存账号
- Added: 一次成功添加的结果（邮箱、是否新账号、登录方式）
- AddAccountError / AddAccountCancelledError: 没有新增账号就结束的面向用户错误；用户中途放弃的
  单独区分
[POS] 添加账号流程。在临时 `--gemini_dir` 中运行 `agy` 登录，零锁零清理不影响当前会话。
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import re
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from agylib import _platform, proxy, roster
from agylib.accounts import (
    LOCK_TIMEOUT_SECONDS,
    AccountError,
    AccountStore,
    parse_login,
)
from agylib.errors import UserFacingError
from agylib.paths import ACCOUNTS_FILE, AGY_BIN
from agylib.probe import OAUTH_MARKER_ENV, install_open_stub
from agylib.termination import exit_on_termination
from agylib.token_slot import FileTokenSlot, ensure_keyring_bypass_marker

# agy gives up on its own after 60 s ("timeout 60s" under the link); the margin covers its start-up.
ATTEMPT_SECONDS = 75.0
SIGN_IN_SECONDS = 60

_POLL_SECONDS = 0.25
_STOP_GRACE_SECONDS = 3.0
# The newline after the URL is what proves it has arrived whole.
_URL = re.compile(r"https://accounts\.google\.com/\S+(?=\s)")
_ANSI = re.compile(r"\x1b(?:\][^\x07]*\x07|\[[0-9;?]*[ -/]*[@-~])")

Emit = Callable[[Mapping[str, object]], None]
Command = Mapping[str, object]


class AddAccountError(UserFacingError):
    """The attempt ended without a new account."""


class AddAccountCancelledError(AddAccountError):
    """The user (or the app that was showing the attempt) walked away."""


@dataclass(frozen=True)
class Added:
    email: str
    is_new: bool  # False when the account was already listed: its login was renewed
    auth_method: str


class _CommandLines:
    """JSON commands, one per line, from the app; end of input means the app is gone."""

    def __init__(self) -> None:
        self._pending = b""

    def feed(self, chunk: bytes) -> list[Command]:
        if not chunk:
            return [{"cmd": "cancel"}]
        *lines, self._pending = (self._pending + chunk).split(b"\n")
        commands: list[Command] = []
        for line in lines:
            with contextlib.suppress(ValueError):
                parsed: object = json.loads(line)
                if isinstance(parsed, dict):
                    commands.append(parsed)
        return commands


class AccountAdder:
    """One isolated sign-in attempt inside an ephemeral `--gemini_dir`."""

    def __init__(
        self,
        store: AccountStore,
        emit: Emit,
        command_fd: int,
        *,
        agy_bin: Path = AGY_BIN,
        accounts_file: Path = ACCOUNTS_FILE,
        attempt_seconds: float = ATTEMPT_SECONDS,
        lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    ) -> None:
        self._store = store
        self._emit = emit
        self._commands = _CommandLines()
        self._command_fd = command_fd
        self._agy_bin = agy_bin
        self._accounts_file = accounts_file
        self._attempt_seconds = attempt_seconds
        self._lock_timeout = lock_timeout
        self._url_sent = False

    def run(self) -> Added:
        with exit_on_termination():
            return self._sign_in()

    def _sign_in(self) -> Added:
        with tempfile.TemporaryDirectory(prefix="agy-add-") as scratch:
            scratch_dir = Path(scratch)
            gemini_dir = scratch_dir / "gemini"
            cli_dir = gemini_dir / "antigravity-cli"
            cli_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            marker = cli_dir / "cache" / "antigravity-keyring-unavailable"
            ensure_keyring_bypass_marker(marker)
            temp_slot = FileTokenSlot(cli_dir / "antigravity-oauth-token")
            env = _platform.agy_spawn_env(
                proxy.with_proxy(
                    {
                        **os.environ,
                        "TERM": "xterm-256color",
                        "PATH": os.pathsep.join(
                            [str(install_open_stub()), os.environ.get("PATH", "")]
                        ),
                        OAUTH_MARKER_ENV: str(scratch_dir / "browser-requested"),
                    }
                )
            )
            argv = [str(self._agy_bin), "--gemini_dir", str(gemini_dir), "-p", "/usage"]
            session = _platform.spawn_pty(self._agy_bin, argv, env)
            try:
                return self._await_login(session, temp_slot)
            finally:
                session.stop(_STOP_GRACE_SECONDS)

    def _await_login(self, session: _platform.PtySession, temp_slot: FileTokenSlot) -> Added:
        events: queue.Queue[tuple[str, bytes]] = queue.Queue()
        stop_reading = threading.Event()

        def pump_commands() -> None:
            while not stop_reading.is_set():
                if not _platform.wait_fd_readable(self._command_fd, 0.1):
                    continue
                try:
                    chunk = os.read(self._command_fd, 4096)
                except OSError:
                    chunk = b""
                events.put(("cmd", chunk))
                if not chunk:
                    return

        def pump_pty() -> None:
            while not stop_reading.is_set():
                chunk = session.read(4096)
                if not chunk and stop_reading.is_set():
                    return
                events.put(("pty", chunk))
                if not chunk:
                    return

        cmd_thread = threading.Thread(target=pump_commands, daemon=True)
        pty_thread = threading.Thread(target=pump_pty, daemon=True)
        cmd_thread.start()
        pty_thread.start()

        deadline = time.monotonic() + self._attempt_seconds
        printed = ""
        agy_open = True
        try:
            while time.monotonic() < deadline:
                remaining = max(0.01, min(_POLL_SECONDS, deadline - time.monotonic()))
                try:
                    kind, chunk = events.get(timeout=remaining)
                except queue.Empty:
                    pass
                else:
                    if kind == "pty":
                        if chunk:
                            printed += _ANSI.sub("", chunk.decode("utf-8", errors="replace"))
                            self._announce_url(printed, deadline)
                        else:
                            agy_open = False
                    elif kind == "cmd":
                        for command in self._commands.feed(chunk):
                            self._apply(command, session)
                if (raw := _read_complete_token(temp_slot)) is not None:
                    return self._accept(raw)
                if not agy_open:
                    raise AddAccountError("授权没有完成，请重新添加")
            raise AddAccountError("授权超时，请重新添加")
        finally:
            stop_reading.set()
            cmd_thread.join(timeout=0.3)

    def _announce_url(self, printed: str, deadline: float) -> None:
        if not self._url_sent and (found := _URL.search(printed)):
            self._url_sent = True
            expires_in = min(SIGN_IN_SECONDS, max(0, round(deadline - time.monotonic())))
            self._emit({"event": "url", "url": found.group(0), "expires_in": expires_in})

    @staticmethod
    def _apply(command: Command, session: _platform.PtySession) -> None:
        kind, value = command.get("cmd"), command.get("value")
        if kind == "cancel":
            raise AddAccountCancelledError("已取消")
        if kind == "code" and isinstance(value, str) and value.strip():
            session.write(value.strip().encode() + b"\r")

    def _accept(self, raw: str) -> Added:
        try:
            login = parse_login(raw)
        except AccountError as exc:
            raise AddAccountError("无法识别登录信息，请重新添加", exc.for_journal()) from exc
        if login.email == "unknown":
            raise AddAccountError("无法识别账号邮箱，请重新添加")
        self._store.write_backup(login.email, raw)
        is_new = roster.add_account(login.email, self._accounts_file)
        if self._store.slot_raw() is None:
            with self._store.locked(self._lock_timeout):
                if self._store.slot_raw() is None:
                    self._store.activate(login.email)
        return Added(login.email, is_new, login.auth_method)


def _read_complete_token(temp_slot: FileTokenSlot) -> str | None:
    """Wait until `temp_slot` exists AND parses as a valid JSON credential payload."""
    try:
        raw = temp_slot.read()
    except AccountError:
        return None
    if raw is None:
        return None
    try:
        parse_login(raw)
    except AccountError:
        return None
    return raw
