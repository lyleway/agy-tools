"""Platform selector exposing a unified backend for macOS and Windows.

[INPUT]
- agylib._platform.contracts::AntigravityApp, AppPaths, FileLockBackend, HookCommands, Keychain,
  ProcessRow, PtySession (POS: 平台契约)
- agylib._platform.darwin (POS: macOS 平台后端)
- agylib._platform.win32 (POS: Windows 平台后端)
[OUTPUT]
- DefaultKeychain / DefaultFileLock: 当前系统的钥匙串与文件锁
- spawn_pty / wait_fd_readable / exec_or_run / probe_popen_kwargs / has_tty / spawn_detached:
  伪终端与子进程的启动（含在调用者退出后继续运行的后台进程）
- descendants / detached_children / live_pids / reap / kill_process_tree / ps_status_rows /
  ps_ancestor_row: 进程树的查询、回收与结束
- termination_signals / supervisor_signals / terminal_sane / desktop_notification:
  要处理的信号、终端复位与桌面通知
- app_paths / hook_commands / ensure_hook_installed / hook_scripts_current / agy_spawn_env /
  command_for / curl_binary / install_browser_stub / antigravity_app: 路径、钩子（含装好的钩子
  是否就是包内版本）、agy 启动环境、curl、浏览器拦截与桌面应用控制
- Keychain / FileLockBackend / PtySession / AntigravityApp / AppPaths / HookCommands / ProcessRow:
  平台契约类型
[POS] 平台分发入口。根据操作系统选择 macOS 或 Windows 后端实现，避免业务模块充斥平台分支。
"""

from __future__ import annotations

import sys

from agylib._platform.contracts import (
    AntigravityApp,
    AppPaths,
    FileLockBackend,
    HookCommands,
    Keychain,
    ProcessRow,
    PtySession,
)

if sys.platform == "win32":
    from agylib._platform.win32 import (
        WinCredKeychain as DefaultKeychain,
    )
    from agylib._platform.win32 import (
        WinFileLock as DefaultFileLock,
    )
    from agylib._platform.win32 import (
        agy_spawn_env,
        antigravity_app,
        app_paths,
        command_for,
        curl_binary,
        descendants,
        desktop_notification,
        detached_children,
        ensure_hook_installed,
        exec_or_run,
        has_tty,
        hook_commands,
        hook_scripts_current,
        install_browser_stub,
        kill_process_tree,
        live_pids,
        probe_popen_kwargs,
        ps_ancestor_row,
        ps_status_rows,
        reap,
        spawn_detached,
        spawn_pty,
        supervisor_signals,
        terminal_sane,
        termination_signals,
        wait_fd_readable,
    )
else:
    from agylib._platform.darwin import (
        MacKeychain as DefaultKeychain,
    )
    from agylib._platform.darwin import (
        PosixFileLock as DefaultFileLock,
    )
    from agylib._platform.darwin import (
        agy_spawn_env,
        antigravity_app,
        app_paths,
        command_for,
        curl_binary,
        descendants,
        desktop_notification,
        detached_children,
        ensure_hook_installed,
        exec_or_run,
        has_tty,
        hook_commands,
        hook_scripts_current,
        install_browser_stub,
        kill_process_tree,
        live_pids,
        probe_popen_kwargs,
        ps_ancestor_row,
        ps_status_rows,
        reap,
        spawn_detached,
        spawn_pty,
        supervisor_signals,
        terminal_sane,
        termination_signals,
        wait_fd_readable,
    )

__all__ = [
    "AntigravityApp",
    "AppPaths",
    "DefaultFileLock",
    "DefaultKeychain",
    "FileLockBackend",
    "HookCommands",
    "Keychain",
    "ProcessRow",
    "PtySession",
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
