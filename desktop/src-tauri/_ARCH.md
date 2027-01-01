# desktop/src-tauri — Rust Shell

> Overall Architecture: [ARCHITECTURE.md](../../ARCHITECTURE.md) · Parent Module: [desktop — Desktop Application](../_ARCH.md)

## Overview

Tauri application shell managing native windows, menus, tray icon, capabilities, and PTY sessions running `agy-core launch`.
`bin/agy-core` and `agylib/*.py` are bundled inside the macOS app resources; the shell invokes them strictly through `agy-core` and never accesses Keychain/account files directly.
`Info.plist` supplies the macOS bundle usage descriptions that let the child `agy` process request the microphone for `/voice`.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `Cargo.lock` | Config | Locked Rust dependency graph. | — |
| `Cargo.toml` | Config | Crate manifest: Rust dependencies (including `arboard` for system clipboard access), release profile flags, and Clippy lints. | — |
| `build.rs` | Helper | Tauri build script: generates the Tauri context and resources; on MSVC targets the linker embeds `windows-app-manifest.xml` into every executable image so test programs can load Common Controls v6. | ✅ |
| `Info.plist` | Config | macOS bundle usage descriptions merged into the app's Info.plist: `NSMicrophoneUsageDescription` and `NSAudioCaptureUsageDescription` for agy's `/voice` dictation and live voice mode. | — |
| `capabilities/default.json` | Config | Window capability permissions: core controls, dragging, focus, folder dialog, tray, and `http(s)` URL opener scope. | — |
| `icons/128x128.png` | Asset | Application icon asset. | — |
| `icons/128x128@2x.png` | Asset | Retina application icon asset. | — |
| `icons/32x32.png` | Asset | Small application icon asset. | — |
| `icons/icon.icns` | Asset | macOS `.icns` bundle icon. | — |
| `icons/icon.ico` | Asset | `.ico` icon asset. | — |
| `icons/icon.png` | Asset | Master PNG icon asset. | — |
| `icons/tray.png` | Asset | Tray icon embedded by `src/tray.rs` (`include_bytes!`). | — |
| `tauri.conf.json` | Config | Base window geometry with drag-and-drop enabled, CSP/security rules, tray icon metadata, and bundled Python core resources (`bin/agy-core`, `agylib/*.py`, `agylib/_platform/*.py`). | — |
| `tauri.macos.conf.json` | Config | macOS bundle overrides (`Overlay` titlebar, `acceptFirstMouse`, `macOSPrivateApi`, drag-and-drop enabled, `.app` target). | — |
| `tauri.windows.bundle.conf.json` | Config | Release Windows NSIS extra resources bundling `agy-hook.exe` and staged portable `python/` runtime. | — |
| `tauri.windows.conf.json` | Config | Windows NSIS per-user installer configuration (`installMode: "currentUser"`, `nsis` target). | — |
| `windows-app-manifest.xml` | Config | Windows application manifest requiring Common Controls v6, which Tauri's dialogs and menus import; embedded by the linker via `build.rs`. | — |
| `src/` | Submodule | `src` — Rust source code implementing Tauri commands, core subprocess bridge, streaming JSONL tasks, PTY sessions, and tray wiring. | [_ARCH.md](src/_ARCH.md) |
| `tests/` | Submodule | `tests` — Rust integration tests validating capability permissions, macOS usage descriptions, and window config as structured data. | [_ARCH.md](tests/_ARCH.md) |

## Module Dependencies

- Notes: Calls the Python core (`agylib`) at runtime exclusively via the `agy-core` command; packages `bin/agy-core` and `agylib/*.py` during app bundling.
