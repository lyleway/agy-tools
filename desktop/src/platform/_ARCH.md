# platform — Platform Adapters

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Workarounds and abstractions for host WebView/OS behavior: macOS vs. Windows shortcut modifiers (`⌘`/`Ctrl+`) and out-of-order `mouseup`/`mousedown` tap events on macOS trackpads.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `env.test.ts` | Test | Verifies macOS vs. Windows platform detection, primary modifier matching, and shortcut label formatting. | — |
| `env.ts` | Helper | Cross-platform modifier detection (`isMacOS`, `isPrimaryMod`) and shortcut formatting (`modShortcut`). | ✅ |
| `swappedClicks.test.ts` | Test | Verifies synthetic click synthesis on swapped mouseup/mousedown sequences without affecting normal clicks. | — |
| `swappedClicks.ts` | Helper | Trackpad tap fix translating ultra-fast macOS WebView taps where `mouseup` arrives before `mousedown` into proper click events. | ✅ |

## Module Dependencies

- Depends on: None
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/terminal`](../terminal/_ARCH.md)
