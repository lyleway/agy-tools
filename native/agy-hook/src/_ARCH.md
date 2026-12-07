# src — agy-hook Native Hook Program

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../../../_ARCH.md)

## Overview

`agy-hook` is one small Rust program that acts as the hook its executable name or first argument asks for: `stop` and `guard` for `agy`'s `Stop` and `PreInvocation` hooks, and `rundll32` as a stand-in that records the browser login. Windows has no shell hook scripts, so this binary takes their place there.
It answers every `Stop` hook and the `PreInvocation` hook of a supervised session without starting Python; only a session that is neither supervised nor deliberately left alone is handed on to the guard. `bin/agy-auto-hook` and `bin/agy-auto-guard` are the shell-script counterparts on macOS.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `main.rs` | Core | Multi-call hook binary. Named `rundll32`, it creates the `AGYQ_OAUTH_MARKER` file when handed a Google OAuth URL instead of opening a browser. With `stop` (also the default), it appends the `Stop` payload as one line to the `AGY_AUTO_EVENTS` file when that is set, and answers `{}`. With `guard` (or named `agy-auto-guard`), it answers `{}` for a supervised or deliberately unsupervised session, otherwise hands the payload to the `agy-auto --guard` beside it, falling back to `agy-core guard`, and answers `{}` when neither is there. | ✅ |

## Module Dependencies

- Depends on: None
- Used by: None
- Notes: At run time `guard` delegates to `bin/agy-auto` or `bin/agy-core` ([`bin`](../../../bin/_ARCH.md)). `agylib/_platform/win32.py` installs the built `agy-hook.exe` as the Windows hook and as the `rundll32.exe` stub, and the Windows installer bundles it (`desktop/src-tauri/tauri.windows.bundle.conf.json`). The crate is `native/agy-hook/Cargo.toml`.
- External libraries: None (Rust standard library only)
