# desktop/src — Frontend

> Overall Architecture: [ARCHITECTURE.md](../../ARCHITECTURE.md) · Parent Module: [desktop — Desktop Application](../_ARCH.md)

## Overview

React + Zustand pure native frontend structured into domain rules & ACP state reducers (`domain`), stores (`state`), UI (`components`), and backend bridge (`bridge`).
UI layers communicate with the backend exclusively through `bridge` (Tauri bridge in desktop windows, simulated ACP mock bridge in plain browsers and Vitest).

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `App.test.tsx` | Test | Application lifecycle, multi-session flows, appearance/font shortcuts, focus restoration, menu actions, and click handling. | — |
| `App.tsx` | Core | Root application component routing startup state vs. main workspace (sidebar, stage, dialogs, toasts), syncing appearance theme (`[data-appearance]`) and `--chat-font-size`, wiring backend events, timers, `⌘1…⌘9` tab shortcuts, and dialog close composer refocus. | ✅ |
| `main.tsx` | Helper | Frontend entrypoint loading ordered stylesheets (`chat.css`, `composer.css`, etc.) and mounting `<App />` or `<TrayPopover />` into `#root`. | ✅ |
| `bridge/` | Submodule | `bridge` — Backend bridge: sole boundary to backend via `types`, Tauri implementation (`tauri`), and browser ACP mock (`mock`, `mock-data`). | [_ARCH.md](bridge/_ARCH.md) |
| `components/` | Submodule | `components` — UI views for sidebar, stage, tray popover (`TrayPopover`, `TrayAccountCard`), native chat (`chat/`), multimodal composer (`composer/`), modals (`dialogs/`), and shared primitives (`ui/`). | [_ARCH.md](components/_ARCH.md) |
| `domain/` | Submodule | `domain` — Pure domain rules: ACP types, update & event reducers, quotas, model catalogs, New Session candidates, proxy validation & masking, session phase semantics, Gemini 4 detection, and formatting. | [_ARCH.md](domain/_ARCH.md) |
| `platform/` | Submodule | `platform` — Platform helpers and fixes compensating for macOS trackpad out-of-order mouseup/mousedown events. | [_ARCH.md](platform/_ARCH.md) |
| `state/` | Submodule | `state` — Zustand state stores (`ui`, `accounts`, `sessions`), user commands, backend event wiring, and local preferences. | [_ARCH.md](state/_ARCH.md) |
| `styles/` | Submodule | `styles` — Ordered global CSS layers: design tokens and base layout, shared controls, native chat/composer styles, and feature panels. | [_ARCH.md](styles/_ARCH.md) |
| `test/` | Submodule | `test` — Frontend Vitest helpers: global setup, mock bridge harness, and New Session dialog fixtures. | [_ARCH.md](test/_ARCH.md) |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](bridge/_ARCH.md), [`desktop/src/components`](components/_ARCH.md), [`desktop/src/components/ui`](components/ui/_ARCH.md), [`desktop/src/platform`](platform/_ARCH.md), [`desktop/src/state`](state/_ARCH.md)
- Used by: None
- External libraries: `marked`, `react`, `react-dom`
