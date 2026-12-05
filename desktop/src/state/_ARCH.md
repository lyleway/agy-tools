# state — State & Commands

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Zustand state stores (`ui`, `accounts`, `sessions`), user command dispatchers, backend event wiring, and persistent local preferences.
Stores call `bridge` for backend actions and delegate business rules to `domain`.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `accounts.test.ts` | Test | Account store tests covering loading, rotation toggling, removal, country page launch, active/yield-gated quota refreshes, and post-login account checks queued behind a running refresh. | — |
| `accounts.ts` | Core | Accounts Zustand store managing snapshot (reloaded one read at a time, so answers cannot finish out of order), account colors, window-focus gating, full or single-account refresh orchestration, and `verifyAccount` checks that wait behind a running refresh. | ✅ |
| `commands.test.ts` | Test | User command tests for launch, close, quit, resume, default proxy updates, and menu actions. | — |
| `commands.ts` | Core | Unified action handlers triggered by menus, shortcuts, and buttons (new/resume/close session, default proxy sync, in-app updates and their release notes, dialogs, quit confirmation). | ✅ |
| `prefs.ts` | Helper | Safe `localStorage` persistence for launch choices, default & recent proxies, account colors, sidebar width, collapse/compact flags, session tabs, and terminal appearance; corrupt values fall back cleanly. | ✅ |
| `sessions.test.ts` | Test | Session store tests for startup, terminal linking, switching, session proxy propagation, persistence, restart restoration, and auto-rotation updates. | — |
| `sessions.ts` | Core | Sessions Zustand store managing active tab list, startup, per-session proxy propagation, restoration on reload, backend status/exit events, and terminal lifecycle. | ✅ |
| `ui.ts` | Core | UI Zustand store tracking modal stack, toast queue, default proxy, startup readiness, and workspace stage dimensions. | ✅ |
| `useNow.ts` | Helper | Periodic clock hook keeping relative timestamps and reset countdowns live. | ✅ |
| `wiring.test.ts` | Test | Integration tests for startup health checks, default proxy boot sync, hook auto-fix, event listeners, refresh timers, and periodic/focus update checks. | — |
| `wiring.ts` | Core | Connects frontend stores to backend event streams, initial checks (a missing agy stops the start and names where it was looked for), boot default proxy sync, foreground refresh/update timers, and hook repairs. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/domain`](../domain/_ARCH.md), [`desktop/src/terminal`](../terminal/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/components/ui`](../components/ui/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `react`, `zustand`
