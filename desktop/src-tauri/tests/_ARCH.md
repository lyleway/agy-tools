# tests — Rust Integration Tests

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src-tauri — Rust Shell](../_ARCH.md)

## Overview

Data-level integration tests validating Tauri capability permissions, macOS usage descriptions, and window settings (including drag-and-drop) so runtime regressions don't slip past compilation.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `capabilities.rs` | Test | Parses `capabilities/default.json` to ensure URL opener scopes and window capabilities remain properly constrained. | — |
| `info_plist.rs` | Test | Reads `Info.plist` to ensure `NSMicrophoneUsageDescription` and `NSAudioCaptureUsageDescription` stay declared for agy's voice features. | — |
| `window.rs` | Test | Parses the base and macOS window configs to ensure macOS window properties (such as `acceptFirstMouse` / focus-click behavior) and drag-and-drop delivery match expectations. | — |

## Module Dependencies

- Depends on: None
- Used by: None
- External libraries: `serde_json`
- Notes: Inspects `capabilities/default.json`, `Info.plist`, and the base/macOS window configs directly as data without coupling to Rust `src` internals.
