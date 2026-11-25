# desktop/src-tauri — Rust Shell

> Overall Architecture: [ARCHITECTURE.md](../../ARCHITECTURE.md) · Parent Module: [desktop — Desktop Application](../_ARCH.md)

## Overview

Tauri application shell managing native windows, menus, OS drag-drop events, tray icon, capabilities, and supervised ACP sessions (`agy-core acp-session`).
`bin/agy-core` and `agylib/*.py` are bundled inside the macOS app resources; the shell invokes them strictly through `agy-core` and never accesses Keychain/account files directly.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `Cargo.lock` | Config | Locked Rust dependency graph. | — |
| `Cargo.toml` | Config | Crate manifest: Rust dependencies (`base64`, `serde_json`, `sha2`, `tauri`), release profile flags, and Clippy lints. | — |
| `build.rs` | Helper | Tauri build script forwarding to `tauri_build`. | — |
| `capabilities/default.json` | Config | Window capability permissions: core controls, dragging, focus, folder/file dialog, tray, and `http(s)` URL opener scope. | — |
| `gen/` | Generated | Tauri build-generated JSON capability schemas under `schemas/`. | — |
| `icons/128x128.png` | Asset | Application icon asset. | — |
| `icons/128x128@2x.png` | Asset | Retina application icon asset. | — |
| `icons/32x32.png` | Asset | Small application icon asset. | — |
| `icons/icon.icns` | Asset | macOS `.icns` bundle icon. | — |
| `icons/icon.ico` | Asset | `.ico` icon asset. | — |
| `icons/icon.png` | Asset | Master PNG icon asset. | — |
| `tauri.conf.json` | Config | Base window geometry, native drag-drop enabled, CSP/security rules, tray icon metadata, and bundled Python core resources (`bin/agy-core`, `agylib/*.py`, `agylib/_platform/*.py`). | — |
| `tauri.macos.conf.json` | Config | macOS bundle overrides (`Overlay` titlebar, `acceptFirstMouse`, `macOSPrivateApi`, `.app` target). | — |
| `tauri.windows.bundle.conf.json` | Config | Release Windows NSIS extra resources bundling `agy-hook.exe` and staged portable `python/` runtime. | — |
| `tauri.windows.conf.json` | Config | Windows NSIS per-user installer configuration (`installMode: "currentUser"`, `nsis` target). | — |
| `src/` | Submodule | `src` — Rust source code implementing Tauri commands, core subprocess bridge, streaming JSONL tasks, ACP session bridge, notifications, and tray wiring. | [_ARCH.md](src/_ARCH.md) |
| `tests/` | Submodule | `tests` — Rust integration tests validating capability permissions and window config as structured data. | [_ARCH.md](tests/_ARCH.md) |

## Module Dependencies

- Notes: Calls the Python core (`agylib`) at runtime exclusively via the `agy-core` command; packages `bin/agy-core` and `agylib/*.py` during app bundling.
