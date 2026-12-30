# src — Rust Shell Source

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src-tauri — Rust Shell](../_ARCH.md)

## Overview

`commands` exposes the Tauri RPC entrypoints for the frontend, routing short JSON queries to `core`, long-running JSONL commands to `stream`, interactive PTY terminals to `sessions`, and per-session proxies to `proxy`; `commands_terminal` does the same for the terminal commands, what sessions show, and the move from the other tool, and `commands_proxy` for the network proxy setting, which the core keeps so that terminal and window share it.
`proc`, `proxy`, `pty`, `shell_env`, and `status` provide shared low-level infrastructure.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `commands.rs` | Core | Tauri command handlers delegating short queries (`health`, `agy_version` — the official agy CLI version against the newest one, asked of the core, whose proxy setting applies to the lookup, `accounts`, `conversations`, `set_rotation_group`, `set_weight`, `set_alias`, `set_subscription`, `remove_account`, `switch_app` — which only forwards the user's consent to quit a running Antigravity as a flag, `set_app_auto_group`, `usage_report` — the usage of today, the last 7 and 30 days and all time from one reading of the usage records), streaming jobs (including starting and stopping the task that switches the Antigravity app's account by itself), PTY sessions (including listing live session ids, reattaching to a live session's output, and asking one to swap accounts in place), the tray popover's quit hand-off (`request_quit`, forwarding to the tray module so the main window runs its shared confirmation), and in-app updates off the main thread with human-readable error strings. | ✅ |
| `commands_proxy.rs` | Core | Tauri command handlers for the network proxy: `proxy_status` (the setting, the proxy a process would really use and whether it answers), `proxy_set` (automatic, manual with an address checked here, or none) and `proxy_bypass` (the hosts that skip the proxy, passed as one value so none is taken for an option), each the matching `agy-core proxy` command. | ✅ |
| `commands_terminal.rs` | Core | Tauri command handlers for the terminal side, each the matching `agy-core` command: `terminal_status` / `terminal_install` / `terminal_uninstall` (the commands in the shell), `display_settings` / `set_display` (whether sessions show the HUD and the terminal title; only those two names are accepted), and `migration_preview` / `migration_apply` / `migration_rollback` (moving from the other tool; the migration itself may wait ten minutes for a system permission dialog). | ✅ |
| `core.rs` | Core | Python core executor resolving `agy-core` (and bundled/PATH `python.exe` on Windows) to run short JSON commands (in the login-shell environment) and build PTY launch args cleanly without flashing console windows. A command that may wait on the user (`run_json_within`) is given its own limit. | ✅ |
| `lib.rs` | Core | App builder registering plugins, managed states (`Sessions`, `Streams`, `Updater`), commands, native menu & tray icon, quit confirmation while sessions are live, teardown cleanup, and stale status file pruning. | ✅ |
| `main.rs` | Helper | Binary entrypoint invoking `lib::run` with Windows console suppression in release builds. | ✅ |
| `menu.rs` | Helper | Adaptive macOS (App/Session/Edit/View/Window) & Windows (File/Session/Edit/View/Help) native menu bar builder forwarding selections via `lib.rs` menu events. On macOS the app menu also opens the terminal settings. | ✅ |
| `platform.rs` | Helper | Isolated OS primitives (`CREATE_NO_WINDOW`, detached spawns, signal/taskkill process-tree teardown, Windows Registry `PATH`, the Microsoft Store `python.exe` alias check, system `curl`, platform status paths). | ✅ |
| `proc.rs` | Helper | Bounded-timeout process runner suppressing child console windows on Windows and collecting stdout/stderr cleanly without hanging on orphaned pipe holders. | ✅ |
| `proxy.rs` | Core | Network proxy URL validation/normalization (`http`/`https`/`socks5`/`socks5h`), loopback-safe env injection for a session's own proxy, and the environment the app goes online with (the login environment plus the variables the core's proxy setting calls for). | ✅ |
| `pty.rs` | Core | Cross-platform PTY spawner opening pseudo-terminal pairs with explicit environment, cwd, initial dimensions, read/write streams, and resize handles. | ✅ |
| `release.rs` | Core | Pure parser of the latest release's `latest.json` update manifest and semver comparator: requires a valid version, picks the running platform's asset, and validates its HTTPS URL and 64-hex SHA-256, returning the release page URL or an error for invalid or missing entries. | ✅ |
| `sessions.rs` | Core | Active session manager pairing one PTY running `agy-core launch` per session (injecting optional session proxy env), forwarding raw terminal bytes via Tauri channels while keeping a bounded recent-output backlog and a replaceable output sink so a reloaded window can reattach (`live_ids`, `attach`), writing a session's in-place swap request beside its status file (`swap`), watching status files, and gracefully stopping `agy` or process trees. | ✅ |
| `shell_env.rs` | Core | Environment resolver capturing login-shell `PATH` + UTF-8 locale on macOS (run with `HOME` pinned to the account's home directory from the system, whatever `$HOME` the app was opened with) and Windows Registry/user `PATH` + `PYTHONUTF8=1` once, dropping an inherited `NO_COLOR` on both so agy in the terminals keeps its colours. | ✅ |
| `status.rs` | Core | Watches per-session `SessionStatus` JSON files emitted by the core, emits changes to the UI, and prunes expired state files. | ✅ |
| `stream.rs` | Core | Streaming task manager running `agy-core refresh`, `agy-core add-account` and `agy-core app-auto` in the login-shell environment, emitting JSONL lines and final `exit` events, piping auth codes/cancellations to stdin, and ending the app's auto-switch task on request. | ✅ |
| `tray.rs` | Core | Menu bar / system tray icon, dynamic summary tooltip, adaptive popover positioning (above bottom taskbars on Windows, below menu bar on macOS), a resync notice to the popover each time it opens (never on tooltip updates, which the popover itself pushes), and context menu; `request_quit` hides the popover, brings the main window forward and emits the `quit` menu action so tray quits share the main window's confirmation and auto-resume choice. | ✅ |
| `updater.rs` | Core | Self-contained macOS & Windows in-app updater orchestrating version checks against the latest release's `latest.json` (the only metadata source, with no API fallback), mandatory SHA-256 verification for staged downloads (going online with the environment it is given), and detached update apply on restart. | ✅ |
| `updater_ops.rs` | Helper | Platform-specific update target checks, pure-Rust `sha2` SHA-256 verification required before install, macOS `.app` tar/ditto swap, and Windows NSIS `/S` apply command builder. | ✅ |

## Module Dependencies

- Depends on: None
- Used by: None
- External libraries: `libc` (macOS), `portable_pty`, `serde`, `serde_json`, `sha2`, `tauri`, `windows-sys` (Windows)
