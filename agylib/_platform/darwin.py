"""macOS / POSIX implementations for keychain, flock, PTY, signals, and processes.

[INPUT]
- agylib._platform.contracts (POS: 平台契约)
- agylib.errors::AccountError (POS: 账户 / Keychain 相关错误)
[OUTPUT]
- MacKeychain / PosixFileLock / PosixPtySession 与 macOS 路径、进程、通知原语
[POS] macOS 平台后端。封装 security CLI、fcntl.flock、pty.fork、ps/killpg 与 osascript。
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import IO, NoReturn

from agylib._platform.contracts import AppPaths, HookCommands, ProcessRow
from agylib._platform.darwin_pty import PosixPtySession, spawn_pty, wait_fd_readable
from agylib.errors import AccountError

__all__ = [
    "MacKeychain",
    "PosixFileLock",
    "PosixPtySession",
    "agy_spawn_env",
    "app_paths",
    "command_for",
    "descendants",
    "desktop_notification",
    "detached_children",
    "ensure_hook_installed",
    "exec_or_run",
    "has_tty",
    "hook_commands",
    "install_browser_stub",
    "kill_process_tree",
    "live_pids",
    "probe_popen_kwargs",
    "ps_ancestor_row",
    "ps_status_rows",
    "reap",
    "spawn_pty",
    "supervisor_signals",
    "terminal_sane",
    "termination_signals",
    "wait_fd_readable",
]

_SECURITY_ITEM_NOT_FOUND = 44
_POLL_SECONDS = 0.05
_NOTIFY_TIMEOUT_SECONDS = 10
_NOTIFY_SCRIPT = (
    "on run argv",
    "display notification (item 1 of argv) with title (item 2 of argv)",
    "end run",
)
_NO_TERMINAL = "??"
_START_TIME_FIELDS = 5
_SAFE_TEXT = re.compile(r"[A-Za-z0-9@+/=:._-]+")


def app_paths() -> AppPaths:
    home = Path.home()
    local_bin = home / ".local" / "bin"
    agy_candidate = local_bin / "agy"
    if not agy_candidate.is_file() and (which := shutil.which("agy")):
        agy_candidate = Path(which)
    return AppPaths(
        sparkle_dir=home / "Library/Application Support/sparkle",
        agy_bin=agy_candidate,
        hook_bin=local_bin / "agy-auto-hook",
        guard_bin=local_bin / "agy-auto-guard",
        real_gemini_dir=home / ".gemini",
        state_dir=home / ".cache/agy-tools",
        runtime_temp_dir=None,
    )


def hook_commands() -> HookCommands:
    return HookCommands(
        stop="[ -x ~/.local/bin/agy-auto-hook ] && ~/.local/bin/agy-auto-hook || echo '{}'",
        guard="[ -x ~/.local/bin/agy-auto-guard ] && ~/.local/bin/agy-auto-guard || echo '{}'",
    )


def ensure_hook_installed(_hook_bin: Path) -> None:
    """macOS CLI hooks are installed as scripts in ~/.local/bin by install/setup."""


class MacKeychain:
    """Reads and writes macOS Keychain passwords via `/usr/bin/security`."""

    def __init__(self, target: str | Path = "") -> None:
        self._target = str(target) if target else ""

    def read(self, service: str, account: str) -> str | None:
        cmd = ["security", "find-generic-password", "-s", service, "-a", account, "-w"]
        if self._target:
            cmd.append(self._target)
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            return proc.stdout.strip()
        if proc.returncode == _SECURITY_ITEM_NOT_FOUND:
            return None
        raise AccountError(
            "读取登录信息失败，请先解锁钥匙串后再试",
            f"keychain read failed: {proc.stderr.strip()}",
        )

    def write(self, service: str, account: str, secret: str) -> None:
        target = self._target or ""
        if not all(_SAFE_TEXT.fullmatch(t) for t in (service, account, secret, target or "-")):
            raise AccountError(
                "登录信息里有无法保存的字符，请重新添加这个账号",
                "refused a keychain write: text outside the safe set",
            )
        command = f"add-generic-password -s {service} -a {account} -w '{secret}' -U {target}\n"
        proc = subprocess.run(
            ["security", "-i"], input=command, capture_output=True, text=True, check=False
        )
        if proc.returncode != 0 or proc.stderr.strip():
            raise AccountError(
                "没能保存登录信息，请确认钥匙串已解锁后再试",
                f"keychain write failed: {proc.stderr.replace(secret, '***').strip()}",
            )

    def delete(self, service: str, account: str) -> None:
        cmd = ["security", "delete-generic-password", "-s", service, "-a", account]
        if self._target:
            cmd.append(self._target)
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode not in (0, _SECURITY_ITEM_NOT_FOUND):
            raise AccountError(
                "没能清除登录信息，请确认钥匙串已解锁后再试",
                f"keychain delete failed: {proc.stderr.strip()}",
            )


class PosixFileLock:
    """Shared/exclusive non-blocking advisory lock backed by `fcntl.flock`."""

    def try_lock(self, handle: IO[str], *, exclusive: bool) -> bool:
        if sys.platform == "win32":
            raise RuntimeError("PosixFileLock is only available on POSIX")
        import fcntl

        mode = (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
        try:
            fcntl.flock(handle, mode)
        except BlockingIOError:
            return False
        return True

    def unlock(self, handle: IO[str]) -> None:
        if sys.platform == "win32":
            raise RuntimeError("PosixFileLock is only available on POSIX")
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_UN)


def format_slot_for_wire(raw: str) -> str:
    """macOS Keychain holds go-keyring-base64:... verbatim."""
    return raw


def _live_ps_rows() -> list[tuple[int, int, int]]:
    try:
        table = subprocess.run(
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


def descendants(root: int) -> list[int]:
    try:
        table = subprocess.run(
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


def detached_children(parent: int) -> set[int]:
    if sys.platform == "win32":
        return set()
    try:
        parent_pgid = os.getpgid(parent)
    except OSError:
        return set()
    return {
        pid for pid, ppid, pgid in _live_ps_rows() if ppid == parent and pgid != parent_pgid
    }


def _ps_alive_pids(pids: list[int]) -> set[int]:
    try:
        table = subprocess.run(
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


def live_pids(pids: Iterable[int]) -> set[int]:
    wanted = [pid for pid in dict.fromkeys(pids) if pid > 0 and _alive(pid)]
    if not wanted:
        return set()
    if sys.platform == "win32":
        return set(wanted)
    return _ps_alive_pids(wanted)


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


def ps_status_rows(timeout: float) -> dict[int, ProcessRow]:
    table = subprocess.run(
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


def ps_ancestor_row(pid: int, timeout: float) -> ProcessRow | None:
    try:
        listing = subprocess.run(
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


def termination_signals() -> tuple[signal.Signals, ...]:
    if sys.platform == "win32":
        return (signal.SIGTERM,)
    return (signal.SIGTERM, signal.SIGHUP)


def supervisor_signals() -> tuple[signal.Signals, ...]:
    if sys.platform == "win32":
        return (signal.SIGINT, signal.SIGTERM)
    return (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def terminal_sane() -> None:
    with contextlib.suppress(OSError):
        subprocess.run(["stty", "sane"], stderr=subprocess.DEVNULL, check=False)


def desktop_notification(message: str, title: str) -> None:
    command = ["osascript"]
    for line in _NOTIFY_SCRIPT:
        command += ["-e", line]
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            [*command, message, title],
            capture_output=True,
            timeout=_NOTIFY_TIMEOUT_SECONDS,
            check=False,
        )


def command_for(binary: Path, args: Sequence[str]) -> list[str]:
    return [str(binary), *args]


def exec_or_run(binary: Path, args: Sequence[str], env: Mapping[str, str]) -> NoReturn:
    executable = str(binary)
    os.execve(executable, [executable, *args], dict(env))


def open_stub_script(oauth_marker_env: str) -> str:
    return (
        "#!/bin/sh\n"
        'case "$*" in\n'
        f'  *accounts.google.com*) : > "${{{oauth_marker_env}}}" ;;\n'
        "esac\n"
        "exit 0\n"
    )


def install_browser_stub(probe_bin_dir: Path, oauth_marker_env: str) -> Path:
    stub = probe_bin_dir / "open"
    script = open_stub_script(oauth_marker_env)
    with contextlib.suppress(OSError):
        if stub.read_text(encoding="utf-8") == script and os.access(stub, os.X_OK):
            return probe_bin_dir
    probe_bin_dir.mkdir(parents=True, exist_ok=True)
    staged = stub.with_name(f"open.{os.getpid()}.tmp")
    staged.write_text(script, encoding="utf-8")
    staged.chmod(0o755)
    staged.replace(stub)
    return probe_bin_dir


def agy_spawn_env(base: Mapping[str, str]) -> dict[str, str]:
    """Force spawned `agy` processes to read the isolated CLI file token slot."""
    env = dict(base)
    env.setdefault("AGY_CLI_FORCE_FILE_TOKEN_STORAGE", "1")
    return env


def kill_process_tree(proc: subprocess.Popen[str]) -> None:
    if sys.platform == "win32":
        if proc.poll() is None:
            proc.kill()
        return
    if proc.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)


def probe_popen_kwargs() -> dict[str, object]:
    return {"start_new_session": True}
