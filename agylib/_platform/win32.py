"""Windows platform adapter aggregating credentials, locks, ConPTY, hooks, and paths.

[INPUT]
- agylib._platform.contracts (POS: 平台契约)
- agylib._platform.win32_conpty (POS: Windows 伪终端)
- agylib._platform.win32_cred (POS: Windows 凭据后端)
- agylib._platform.win32_proc (POS: Windows 进程与锁后端)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
[OUTPUT]
- WinCredKeychain / WinFileLock: 凭据管理器钥匙串与 LockFileEx 文件锁（转出自 win32_cred、
  win32_proc）
- spawn_pty / wait_fd_readable / exec_or_run / probe_popen_kwargs / has_tty / spawn_detached:
  ConPTY 伪终端、管道可读探测与子进程的启动（含在调用者退出后继续运行的后台进程）
- descendants / detached_children / live_pids / reap / kill_process_tree / ps_status_rows /
  ps_ancestor_row: 进程树的查询、回收与结束
- termination_signals / supervisor_signals / terminal_sane / desktop_notification:
  要处理的信号（含 SIGBREAK）、控制台模式恢复与 toast 通知
- app_paths / hook_commands / ensure_hook_installed / hook_scripts_current / agy_spawn_env /
  command_for / curl_binary / install_browser_stub: 路径、钩子命令、agy-hook.exe 的安装与是否
  已是包内的版本、agy 启动环境、System32 的 curl 与浏览器拦截 stub
- antigravity_app: 不支持，恒为 None
[POS] Windows 平台后端。收口 Windows 路径、钩子命令、原生 stub、控制台恢复与通知；Antigravity
      桌面应用的进程控制明确不支持。
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as wt
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NoReturn

from agylib._platform.contracts import AntigravityApp, AppPaths, HookCommands, PtySession
from agylib._platform.win32_conpty import spawn_pty as _conpty_spawn
from agylib._platform.win32_cred import WinCredKeychain
from agylib._platform.win32_proc import (
    WinFileLock,
    descendants,
    detached_children,
    live_pids,
    ps_ancestor_row,
    ps_status_rows,
    reap,
)
from agylib.errors import UserFacingError

__all__ = [
    "WinCredKeychain",
    "WinFileLock",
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

_SIGBREAK_ATTR = getattr(signal, "SIGBREAK", None)
_STDIN_CONSOLE_MODES = 0x0001 | 0x0002 | 0x0004  # PROCESSED_INPUT | LINE_INPUT | ECHO_INPUT
_STDOUT_CONSOLE_MODES = 0x0001 | 0x0004  # PROCESSED_OUTPUT | VIRTUAL_TERMINAL_PROCESSING
_STD_INPUT_HANDLE = -10
_STD_OUTPUT_HANDLE = -11
_DETACHED_PROCESS = 0x00000008
_CREATE_NO_WINDOW = 0x08000000


def _local_appdata() -> Path:
    raw = os.environ.get("LOCALAPPDATA")
    return Path(raw) if raw else Path.home() / "AppData" / "Local"


def _repo_or_bundled_hook_exe() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    candidates = [
        root / "bin" / "agy-hook.exe",
        root / "native" / "agy-hook" / "target" / "release" / "agy-hook.exe",
        root / "native" / "agy-hook" / "target" / "debug" / "agy-hook.exe",
        _local_appdata() / "agy-tools" / "bin" / "agy-hook.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    if which := shutil.which("agy-hook"):
        return Path(which)
    return None


def app_paths() -> AppPaths:
    home = Path.home()
    local_app = _local_appdata()
    agy_candidate = local_app / "agy" / "bin" / "agy.exe"
    if not agy_candidate.is_file() and (which := shutil.which("agy")):
        agy_candidate = Path(which)
    hook_bin = local_app / "agy-tools" / "bin" / "agy-hook.exe"
    return AppPaths(
        sparkle_dir=local_app / "sparkle",
        agy_bin=agy_candidate,
        hook_bin=hook_bin,
        guard_bin=hook_bin,
        real_gemini_dir=home / ".gemini",
        state_dir=local_app / "agy-tools" / "cache",
        runtime_temp_dir=local_app / "agy-tools" / "tmp",
    )


def hook_commands() -> HookCommands:
    # cmd.exe runs hook commands verbatim; %LOCALAPPDATA% avoids user path escaping issues.
    hook = r"%LOCALAPPDATA%\agy-tools\bin\agy-hook.exe"
    return HookCommands(
        stop=f'if exist "{hook}" ("{hook}" stop) else (echo {{}})',
        guard=f'if exist "{hook}" ("{hook}" guard) else (echo {{}})',
        answers_commands=False,
    )


def _is_copy_of(source: Path, hook_bin: Path) -> bool:
    try:
        return hook_bin.is_file() and hook_bin.stat().st_size == source.stat().st_size
    except OSError:
        return False


def hook_scripts_current(hook_bin: Path) -> bool:
    """Whether the installed agy-hook.exe is the bundled one; none bundled, none to judge."""
    source = _repo_or_bundled_hook_exe()
    return source is None or source.resolve() == hook_bin.resolve() or _is_copy_of(source, hook_bin)


def ensure_hook_installed(hook_bin: Path) -> None:
    source = _repo_or_bundled_hook_exe()
    if source is None or source.resolve() == hook_bin.resolve():
        return
    hook_bin.parent.mkdir(parents=True, exist_ok=True)
    if _is_copy_of(source, hook_bin):
        return
    staged = hook_bin.with_name(f"agy-hook.{os.getpid()}.tmp")
    shutil.copyfile(source, staged)
    staged.replace(hook_bin)


def antigravity_app() -> AntigravityApp | None:
    """Unsupported: how the Windows app stores its login and how it quits are unverified."""
    return None


def has_tty(tty: str) -> bool:
    return tty != "??"


def termination_signals() -> tuple[signal.Signals, ...]:
    if isinstance(_SIGBREAK_ATTR, signal.Signals):
        return (signal.SIGTERM, _SIGBREAK_ATTR)
    return (signal.SIGTERM,)


def supervisor_signals() -> tuple[signal.Signals, ...]:
    if isinstance(_SIGBREAK_ATTR, signal.Signals):
        return (signal.SIGINT, signal.SIGTERM, _SIGBREAK_ATTR)
    return (signal.SIGINT, signal.SIGTERM)


def terminal_sane() -> None:
    if sys.platform != "win32":
        return
    with contextlib.suppress(OSError):
        k32 = ctypes.WinDLL("kernel32", use_last_error=False)
        for std_id, mode in (
            (_STD_INPUT_HANDLE, _STDIN_CONSOLE_MODES),
            (_STD_OUTPUT_HANDLE, _STDOUT_CONSOLE_MODES),
        ):
            handle = k32.GetStdHandle(std_id)
            if handle:
                cur = wt.DWORD(0)
                if k32.GetConsoleMode(handle, ctypes.byref(cur)):
                    k32.SetConsoleMode(handle, cur.value | mode)


def desktop_notification(message: str, title: str) -> None:
    if sys.platform != "win32":
        return
    # Fire-and-forget lightweight balloon/toast via PowerShell without flashing a console window.
    safe_title = title.replace("'", "''")
    safe_msg = message.replace("'", "''")
    ps_script = (
        "[Windows.UI.Notifications.ToastNotificationManager, "
        "Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$nodes = $xml.GetElementsByTagName('text');"
        f"$nodes.Item(0).AppendChild($xml.CreateTextNode('{safe_title}')) > $null;"
        f"$nodes.Item(1).AppendChild($xml.CreateTextNode('{safe_msg}')) > $null;"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml);"
        "[Windows.UI.Notifications.ToastNotificationManager]"
        "::CreateToastNotifier('Agy 管家').Show($toast)"
    )
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_DETACHED_PROCESS | _CREATE_NO_WINDOW,
        )


def command_for(binary: Path, args: Sequence[str]) -> list[str]:
    if binary.suffix.lower() == ".py" and binary.is_file():
        return [sys.executable, str(binary), *args]
    return [str(binary), *args]


def curl_binary() -> str:
    """The curl Windows ships in System32, as the app's own update check finds it."""
    root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
    system_curl = Path(root, "System32", "curl.exe") if root else None
    return str(system_curl) if system_curl is not None and system_curl.is_file() else "curl.exe"


def exec_or_run(binary: Path, args: Sequence[str], env: Mapping[str, str]) -> NoReturn:
    # On Windows os.execve detaches into the background and drops console ownership; wait cleanly.
    proc = subprocess.run(command_for(binary, args), env=dict(env), check=False)
    sys.exit(proc.returncode)


def install_browser_stub(probe_bin_dir: Path, _oauth_marker_env: str) -> Path:
    stub = probe_bin_dir / "rundll32.exe"
    source = _repo_or_bundled_hook_exe()
    if source is None:
        raise UserFacingError(
            "找不到内置的浏览器拦截组件 agy-hook.exe",
            "missing compiled agy-hook.exe for Windows rundll32 browser stub",
        )
    with contextlib.suppress(OSError):
        if stub.is_file() and stub.stat().st_size == source.stat().st_size:
            return probe_bin_dir
    probe_bin_dir.mkdir(parents=True, exist_ok=True)
    staged = stub.with_name(f"rundll32.{os.getpid()}.tmp")
    shutil.copyfile(source, staged)
    staged.replace(stub)
    return probe_bin_dir


def agy_spawn_env(base: Mapping[str, str]) -> dict[str, str]:
    env = dict(base)
    env.setdefault("AGY_CLI_DISABLE_AUTO_UPDATE", "true")
    env.setdefault("AGY_CLI_FORCE_FILE_TOKEN_STORAGE", "1")
    temp_dir = app_paths().runtime_temp_dir
    if temp_dir is not None:
        with contextlib.suppress(OSError):
            temp_dir.mkdir(parents=True, exist_ok=True)
            short_tmp = str(temp_dir)
            env.setdefault("TEMP", short_tmp)
            env.setdefault("TMP", short_tmp)
    return env


def kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is None:
        targets = descendants(proc.pid)
        proc.kill()
        if targets:
            reap(targets, 0.5)


def probe_popen_kwargs() -> dict[str, object]:
    return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)}


def spawn_detached(argv: Sequence[str]) -> None:
    """Start `argv` with no input or output and no console, so it outlives the caller."""
    subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_DETACHED_PROCESS | _CREATE_NO_WINDOW,
    )


def wait_fd_readable(fd: int, timeout: float) -> bool:
    """Peek Windows pipe availability without blocking indefinitely across cancellation."""
    if sys.platform != "win32":
        return True
    import msvcrt

    try:
        handle = msvcrt.get_osfhandle(fd)
    except OSError:
        return True
    avail = wt.DWORD(0)
    ok = ctypes.windll.kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(avail), None)
    if not ok or avail.value > 0:
        return True
    time.sleep(min(timeout, 0.05))
    return False


def spawn_pty(binary: Path, argv: Sequence[str], env: Mapping[str, str]) -> PtySession:
    return _conpty_spawn(binary, argv, env)
