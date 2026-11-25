# tests — Rust Integration Tests

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src-tauri — Rust Shell](../_ARCH.md)

## Overview

Data-level integration tests validating Tauri capability permissions and window settings so runtime regressions don't slip past compilation.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `capabilities.rs` | Test | Parses `capabilities/default.json` to ensure URL opener scopes and window capabilities remain properly constrained. | — |
| `window.rs` | Test | Parses `tauri.macos.conf.json` to ensure macOS window properties (such as `acceptFirstMouse` / focus-click behavior) match expectations. | — |

## Module Dependencies

- Depends on: None
- Used by: None
- External libraries: `serde_json`
- Notes: Inspects `capabilities/default.json` and `tauri.macos.conf.json` directly as JSON data without coupling to Rust `src` internals.
