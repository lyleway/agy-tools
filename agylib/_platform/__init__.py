"""Platform selector exposing a unified backend for macOS and Windows.

[INPUT]
- agylib._platform.darwin / agylib._platform.win32 (POS: 平台后端实现)
[OUTPUT]
- backend helpers selected once according to `sys.platform`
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
        install_browser_stub,
        kill_process_tree,
        live_pids,
        probe_popen_kwargs,
        ps_ancestor_row,
        ps_status_rows,
        reap,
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
        install_browser_stub,
        kill_process_tree,
        live_pids,
        probe_popen_kwargs,
        ps_ancestor_row,
        ps_status_rows,
        reap,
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
