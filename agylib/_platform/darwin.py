"""macOS / POSIX implementations for keychain, flock, PTY, signals, and process facade.

[INPUT]
- agylib._platform.contracts (POS: 平台契约)
- agylib._platform.darwin_app::MacAntigravityApp (POS: macOS 桌面应用进程控制)
- agylib._platform.darwin_proc (POS: macOS 进程树后端)
- agylib._platform.darwin_pty (POS: POSIX PTY 后端)
- agylib.errors::AccountError (POS: 面向用户的错误)
[OUTPUT]
- MacKeychain / PosixFileLock: 用 security 命令与 flock 实现的钥匙串与文件锁
- PosixPtySession / spawn_pty / wait_fd_readable / has_tty / exec_or_run / probe_popen_kwargs /
  spawn_detached: 伪终端、终端判定与子进程的启动（含在调用者退出后继续运行的后台进程）
- descendants / detached_children / live_pids / reap / kill_process_tree / ps_status_rows /
  ps_ancestor_row: 进程树的查询、回收与结束
- termination_signals / supervisor_signals / terminal_sane / desktop_notification:
  要处理的信号、终端复位与桌面通知
- app_paths / hook_commands / ensure_hook_installed / hook_scripts_current / agy_spawn_env /
  command_for / curl_binary / install_browser_stub: 路径、钩子命令（ensure_hook_installed 把包内
  钩子脚本装到 ~/.local/bin，hook_scripts_current 判断装好的副本是否就是包内的版本）、agy 启动
  环境、curl 与浏览器拦截 stub
- antigravity_app: 可控制的 Antigravity 桌面应用
[POS] macOS 平台后端。封装 security CLI、fcntl.flock、PTY 与通知，进程树操作委托给 darwin_proc，
      桌面应用进程控制委托给 darwin_app。
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import IO, NoReturn

from agylib._platform import darwin_proc as _proc
from agylib._platform.contracts import AntigravityApp, AppPaths, HookCommands, ProcessRow
from agylib._platform.darwin_app import MacAntigravityApp
from agylib._platform.darwin_proc import has_tty, reap
from agylib._platform.darwin_pty import PosixPtySession, spawn_pty, wait_fd_readable
from agylib.errors import AccountError

__all__ = [
    "MacKeychain",
    "PosixFileLock",
    "PosixPtySession",
    "agy_spawn_env",
    "antigravity_app",
    "app_paths",
    "command_for",
    "curl_binary",
    "descendants",
    "desktop_notification",
    "detached_children",
    "ensure_hook_installed",
    "exec_or_run",
    "has_tty",
    "hook_commands",
    "hook_scripts_current",
    "install_browser_stub",
    "kill_process_tree",
    "live_pids",
    "probe_popen_kwargs",
    "ps_ancestor_row",
    "ps_status_rows",
    "reap",
    "spawn_detached",
    "spawn_pty",
    "supervisor_signals",
    "terminal_sane",
    "termination_signals",
    "wait_fd_readable",
]

_SECURITY_ITEM_NOT_FOUND = 44
_NOTIFY_TIMEOUT_SECONDS = 10
_NOTIFY_SCRIPT = (
    "on run argv",
    "display notification (item 1 of argv) with title (item 2 of argv)",
    "end run",
)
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
        answers_commands=True,
    )


def _hook_script_source(name: str) -> Path:
    """Where the bundled hook script `name` lives: the repo's bin/, or core/bin/ in the app."""
    return Path(__file__).resolve().parents[2] / "bin" / name


def _hook_script_pairs(hook_bin: Path) -> tuple[tuple[Path, Path], ...]:
    """Each bundled hook script with the copy of it that agy's hooks.json runs."""
    return (
        (_hook_script_source("agy-auto-hook"), hook_bin),
        (_hook_script_source("agy-auto-guard"), hook_bin.with_name("agy-auto-guard")),
    )


def _is_copy_of(source: Path, dest: Path) -> bool:
    try:
        return dest.is_file() and dest.read_bytes() == source.read_bytes()
    except OSError:
        return False


def _install_hook_script(source: Path, dest: Path) -> None:
    if not source.is_file():
        return
    if _is_copy_of(source, dest):
        # A copy that cannot be made executable is replaced below.
        with contextlib.suppress(OSError):
            dest.chmod(0o755)
            return
    dest.parent.mkdir(parents=True, exist_ok=True)
    staged = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
    shutil.copyfile(source, staged)
    staged.chmod(0o755)
    # Replaces a stale copy or a dangling symlink itself, never its target.
    staged.replace(dest)


def ensure_hook_installed(hook_bin: Path) -> None:
    """Put the bundled hook scripts where agy's hooks.json expects them: ~/.local/bin."""
    for source, dest in _hook_script_pairs(hook_bin):
        _install_hook_script(source, dest)


def hook_scripts_current(hook_bin: Path) -> bool:
    """Whether the scripts agy runs are the bundled ones and executable (none bundled: yes)."""
    return all(
        not source.is_file() or (_is_copy_of(source, dest) and os.access(dest, os.X_OK))
        for source, dest in _hook_script_pairs(hook_bin)
    )


def antigravity_app() -> AntigravityApp | None:
    return MacAntigravityApp()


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


def descendants(root: int) -> list[int]:
    return _proc.descendants(root, run_cmd=subprocess.run)


def detached_children(parent: int) -> set[int]:
    return _proc.detached_children(parent, run_cmd=subprocess.run)


def live_pids(pids: Iterable[int]) -> set[int]:
    return _proc.live_pids(pids, run_cmd=subprocess.run)


def ps_status_rows(timeout: float) -> dict[int, ProcessRow]:
    return _proc.ps_status_rows(timeout, run_cmd=subprocess.run)


def ps_ancestor_row(pid: int, timeout: float) -> ProcessRow | None:
    return _proc.ps_ancestor_row(pid, timeout, run_cmd=subprocess.run)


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


def curl_binary() -> str:
    """The system's curl by its fixed path, as the app's own update check finds it."""
    return "/usr/bin/curl"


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


def kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        if proc.poll() is None:
            proc.kill()
        return
    if proc.poll() is None:
        # A group whose last member has exited but is not reaped yet is refused with EPERM.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)


def probe_popen_kwargs() -> dict[str, object]:
    return {"start_new_session": True}


def spawn_detached(argv: Sequence[str]) -> None:
    """Start `argv` with no input or output, in a session of its own so it outlives the caller."""
    subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
