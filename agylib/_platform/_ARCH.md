# _platform — Platform Backends

> Overall Architecture: [ARCHITECTURE.md](../../ARCHITECTURE.md) · Parent Module: [agylib — Python Core](../_ARCH.md)

## Overview

`__init__.py` picks the macOS (POSIX) or the Windows backend once, by `sys.platform`, and exposes it under one set of names, so no other `agylib` module branches on the operating system; `contracts.py` holds the types both backends satisfy.
Each backend covers credential storage (Keychain / Credential Manager), file locks, pseudo-terminals, background processes that outlive their caller, process trees, signals, hook commands, paths, the system `curl` and the browser-login stub; only macOS controls the Antigravity desktop app.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `__init__.py` | Core | Platform selector: exposes one backend (macOS/POSIX or Windows) under one set of names, with the contract types alongside, so business modules carry no platform branches. | ✅ |
| `contracts.py` | Core | Typed protocols and records both backends satisfy: `Keychain`, `FileLockBackend`, `PtySession`, `AntigravityApp`, `AppPaths`, `HookCommands` (what the two hooks run, and whether the guard answers the commands typed into a session: macOS yes, Windows no), `ProcessRow`. | ✅ |
| `darwin.py` | Core | macOS / POSIX backend: Keychain through the `security` command, `flock` file locks, signals, notifications, `spawn_detached` (a process with no input or output, in a session of its own, that goes on after its caller ends), paths, hook commands (`ensure_hook_installed` copies the bundled hook scripts into `~/.local/bin`, replacing stale copies and dangling links; `hook_scripts_current` says whether the copies are the bundled ones and executable), `curl` and the browser-login stub; the PTY comes from `darwin_pty`, the process tree from `darwin_proc`, the desktop app from `darwin_app`. | ✅ |
| `darwin_app.py` | Helper | The Antigravity desktop app on macOS: whether the system knows it is installed (the usual folders first, then the system's app registry), every process of it by bundle id, asks only the main process to quit (never kills), asks what outlives it one by one, and reopens the app with `open`. | ✅ |
| `darwin_proc.py` | Helper | Process-tree inspection from `ps` and `os.killpg`: descendants, detached children, liveness, and graceful reaping. | ✅ |
| `darwin_pty.py` | Helper | POSIX pseudo-terminal subprocess through `pty.fork()`: the caller's signal handlers are masked between fork and exec, and a session is ended before its fd is closed so XNU never blocks. | ✅ |
| `win32.py` | Core | Windows backend: paths, hook commands with the install of `agy-hook.exe`, console restore, toast notifications, `spawn_detached` (no input or output and no console, so it outlives its caller), the System32 `curl`, and `agy-hook.exe` as the `rundll32` browser-login stub; Credential Manager, ConPTY and process/lock primitives come from `win32_cred`, `win32_conpty` and `win32_proc`; the Antigravity app is not controlled (`antigravity_app()` is `None`). | ✅ |
| `win32_conpty.py` | Helper | Windows ConPTY pseudo-terminal through `ctypes` (`CreatePseudoConsole`), wired like `portable-pty` so piped console children still bind to the pseudo console. | ✅ |
| `win32_cred.py` | Helper | Windows Credential Manager keychain through `ctypes` calls to Advapi32 (`CredReadW` / `CredWriteW` / `CredDeleteW`), laid out like go-keyring. | ✅ |
| `win32_proc.py` | Helper | Windows process snapshot (Toolhelp32), `LockFileEx` file locks and Win32 process-tree primitives. | ✅ |

## Module Dependencies

- Depends on: [`agylib`](../_ARCH.md) (only `errors.py`)
- Used by: [`agylib`](../_ARCH.md), [`tests`](../../tests/_ARCH.md)
- Notes: The desktop app bundles `*.py` of this folder with the core (`desktop/src-tauri/tauri.conf.json`). `win32.py` installs the built `agy-hook.exe` ([`native/agy-hook`](../../native/agy-hook/src/_ARCH.md)) as the Windows hook and as the `rundll32` stub.
- External libraries: None (Python standard library only)
