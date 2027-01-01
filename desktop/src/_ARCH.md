# desktop/src — Frontend

> Overall Architecture: [ARCHITECTURE.md](../../ARCHITECTURE.md) · Parent Module: [desktop — Desktop Application](../_ARCH.md)

## Overview

React + Zustand frontend structured into domain rules (`domain`), stores (`state`), UI (`components`), backend bridge (`bridge`), and managed terminals (`terminal`).
The main window is a three-column workspace: the collapsible session column on the left, the CLI workbench in the middle, and the collapsible quota column on the right.
UI layers communicate with the backend exclusively through `bridge` (Tauri bridge in desktop windows, simulated mock bridge in plain browsers).

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `App.test.tsx` | Test | Application lifecycle, sessions, menu actions, window behavior (including the quit confirmation's default-checked auto-resume choices, saving only the checked sessions and leaving them untouched on cancel), and click handling. | — |
| `App.workspace.test.tsx` | Test | The three-column workspace: both side columns open on startup, each hides to a rail and reopens independently with its state remembered, dragging either separator saves the final width, and a column stops at the workbench minimum while dragging wider. | — |
| `App.tsx` | Core | Root application component routing startup state vs. the three-column workspace (session column, CLI workbench, quota column, dialogs, toasts), keeping both side columns' collapsed state and dragged widths in local preferences and fitting them to the window so the workbench keeps its minimum width, wiring backend events, quota timers, platform `⌘`/`Ctrl` `1…9` tab shortcuts, adaptive titlebar spacing, macOS trackpad click fixes, and suppression of the WebView default context menu outside terminal and editable fields. | ✅ |
| `main.tsx` | Helper | Frontend entrypoint loading ordered stylesheets and mounting `<App />` or `<TrayPopover />` into `#root`. | ✅ |
| `bridge/` | Submodule | `bridge` — Backend bridge: sole boundary to backend via `types`, Tauri implementation (`tauri`), and browser mock (`mock`, `mock-data`). | [_ARCH.md](bridge/_ARCH.md) |
| `components/` | Submodule | `components` — UI views for the collapsible session and quota columns, the workbench stage, and sessions (including inline session renaming), with modals under `dialogs`, the usage panel's parts under `usage` and shared primitives under `ui`. | [_ARCH.md](components/_ARCH.md) |
| `domain/` | Submodule | `domain` — Pure domain rules: quota & health calculation, model catalogs, rotation groups, New Session candidates & model choices, proxy validation & credential masking, session phase semantics, titles and custom names, Gemini 4 Neon/Carbon detection, formatting, and the usage statistics (periods, number writing, chart, heatmap and model rows). Also the terminal command states and the plan of moving from the other tool. | [_ARCH.md](domain/_ARCH.md) |
| `platform/` | Submodule | `platform` — Platform adapters: macOS vs. Windows shortcut modifiers and labels, and the macOS trackpad out-of-order mouseup/mousedown tap fix. | [_ARCH.md](platform/_ARCH.md) |
| `state/` | Submodule | `state` — Zustand state stores (`ui`, `accounts`, `sessions`), user commands, backend event wiring, and local preferences. Also the terminal settings, the usage statistics and the move from the other tool. | [_ARCH.md](state/_ARCH.md) |
| `styles/` | Submodule | `styles` — Ordered global CSS layers: design tokens and base layout, shared controls, and feature panels. | [_ARCH.md](styles/_ARCH.md) |
| `terminal/` | Submodule | `terminal` — Managed xterm terminal instances kept outside React alongside themes, size estimation, and GPU rendering for the terminal on screen. | [_ARCH.md](terminal/_ARCH.md) |
| `test/` | Submodule | `test` — Frontend Vitest helpers: global setup, mock bridge harness, terminal stubs, New Session and Account Management dialog fixtures, and usage reports. | [_ARCH.md](test/_ARCH.md) |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](bridge/_ARCH.md), [`desktop/src/components`](components/_ARCH.md), [`desktop/src/components/ui`](components/ui/_ARCH.md), [`desktop/src/platform`](platform/_ARCH.md), [`desktop/src/state`](state/_ARCH.md), [`desktop/src/terminal`](terminal/_ARCH.md)
- Used by: None
- External libraries: `react`, `react-dom`
