# src — Rust Shell Source

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src-tauri — Rust Shell](../_ARCH.md)

## Overview

`commands` exposes all Tauri RPC entrypoints for the frontend, routing short JSON queries to `core`, long-running JSONL commands to `stream`, native ACP stdio sessions (`agy-core acp-session`) to `acp_sessions`, and default network proxy updates to `proxy`.
`proc`, `proxy`, `platform`, and `shell_env` provide shared low-level infrastructure.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `acp_sessions.rs` | Core | Spawns `agy-core acp-session` under optional per-session proxy env, streams NDJSON events over Tauri Channels, dispatches stdin JSON commands, handles graceful teardown/process-tree cleanup, and reads local image files as base64 data URIs. | ✅ |
| `commands.rs` | Core | Tauri command handlers delegating short queries (`health`, `accounts`, `conversations`, `set_rotation`, `remove_account`), streaming jobs, ACP sessions (`create_session`, `send_acp_command`, `close_session`, `running_sessions`), quit confirmation routing (`request_quit`, `quit_app`), desktop notifications, image previews, default proxy updates (`set_default_proxy`), and in-app updates off the main thread. | ✅ |
| `core.rs` | Core | Python core executor resolving `agy-core` (and bundled/PATH `python.exe` on Windows) to run short JSON commands and build `agy-core acp-session` invocations cleanly without flashing console windows. | ✅ |
| `lib.rs` | Core | App builder registering plugins, managed states (`AppProxy`, `Sessions`, `Streams`, `Updater`), commands, native menu, OS drag-drop events (`file-drag`), tray icon, quit confirmation while sessions are live, and teardown cleanup. | ✅ |
| `main.rs` | Helper | Binary entrypoint invoking `lib::run` with Windows console suppression in release builds. | ✅ |
| `menu.rs` | Helper | Adaptive macOS (App/Session/Edit/View/Window) & Windows (File/Session/Edit/View/Help) native menu bar builder forwarding selections via `lib.rs` menu events. | ✅ |
| `platform.rs` | Helper | Isolated OS primitives (`CREATE_NO_WINDOW`, detached spawns, signal/taskkill process-tree teardown, Windows Registry `PATH`, system `curl`, desktop toast notifications). | ✅ |
| `proc.rs` | Helper | Bounded-timeout process runner suppressing child console windows on Windows and collecting stdout/stderr cleanly without hanging on orphaned pipe holders. | ✅ |
| `proxy.rs` | Core | Network proxy URL validation/normalization (`http`/`https`/`socks5`/`socks5h`), shared default proxy state (`AppProxy`), and loopback-safe env injection. | ✅ |
| `release.rs` | Core | Pure GitHub Releases metadata parser, semver comparator, and macOS/Windows asset + SHA-256 extractor. | — |
| `shell_env.rs` | Core | Environment resolver capturing login-shell `PATH` + UTF-8 locale on macOS and Windows Registry/user `PATH` + `PYTHONUTF8=1` once. | ✅ |
| `stream.rs` | Core | Streaming task manager running `agy-core refresh` and `agy-core add-account` under the configured `AppProxy` env, emitting JSONL lines and final `exit` events, and piping auth codes/cancellations to stdin. | ✅ |
| `tray.rs` | Core | Menu bar / system tray icon, dynamic summary tooltip, adaptive popover positioning (above bottom taskbars on Windows, below menu bar on macOS), and context menu. | ✅ |
| `updater.rs` | Core | Self-contained macOS & Windows in-app updater orchestrating version checks, staged downloads, and detached update apply on restart. | ✅ |
| `updater_ops.rs` | Helper | Platform-specific update target checks, pure-Rust `sha2` SHA-256 verification, macOS `.app` tar/ditto swap, and Windows NSIS `/S` apply command builder. | ✅ |

## Module Dependencies

- Depends on: None
- Used by: None
- External libraries: `base64`, `libc` (macOS), `serde`, `serde_json`, `sha2`, `tauri`, `windows-sys` (Windows)
