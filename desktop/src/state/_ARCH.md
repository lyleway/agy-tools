# state — State & Commands

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Zustand state stores (`ui`, `accounts`, `sessions`), user command dispatchers, backend event wiring, and persistent local preferences.
Stores call `bridge` for backend actions and delegate business rules and ACP event reduction to `domain`.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `accounts.test.ts` | Test | Account store tests covering loading, coalesced reloads, debounced refresh progress reloads, rotation toggling, removal, and yield-gated refreshes. | — |
| `accounts.ts` | Core | Accounts Zustand store managing snapshot, account colors, single-flight coalesced `reload()` & debounced progress reloads, window-focus gating, tray sync, and full or single-account refresh orchestration. | ✅ |
| `commands.test.ts` | Test | User command tests for session launch, close, quit, in-place vs restart resume, default proxy updates, and menu actions. | — |
| `commands.ts` | Core | Unified action handlers triggered by menus, shortcuts, and buttons (new/resume/close session, live account switch vs restart, default proxy sync, updates, quit confirmation). | ✅ |
| `prefs.ts` | Helper | Safe `localStorage` persistence for launch choices, default & recent proxies, account colors, sidebar width, collapse/compact flags, UI appearance & chat font size, and restorable ACP sessions. | ✅ |
| `sessions.test.ts` | Test | Session store tests for ACP startup, multimodal messaging, permissions/elicitations, rotation toasts, unread desktop notifications, persistence, and connection problems. | — |
| `sessions.ts` | Core | Sessions Zustand store driving multi-tab native ACP conversations: prompts/attachments, cancel, live config switches, manual account rotation, permission/elicitation replies, `@` workspace file queries, drafts, and session persistence. | ✅ |
| `ui.ts` | Core | UI Zustand store tracking modal stack, toast queue, default proxy, startup readiness, theme appearance (`auto`/`dark`/`light`), chat font size, and native file drag-over indicator. | ✅ |
| `useNow.ts` | Helper | Periodic clock hook keeping relative timestamps and reset countdowns live. | ✅ |
| `wiring.test.ts` | Test | Integration tests for startup health checks, default proxy boot sync, hook auto-fix, OS drag-drop events, refresh timers, and periodic/focus update checks. | — |
| `wiring.ts` | Core | Connects frontend stores to backend event streams (`menu`, `refresh`, `file-drag`), initial checks, boot default proxy sync, foreground refresh/update timers, and hook repairs. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/domain`](../domain/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/components/ui`](../components/ui/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `react`, `zustand`
