# state — State & Commands

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Zustand state stores (`ui`, `accounts`, `sessions`, `appAuto`), user command dispatchers, backend event wiring, and persistent local preferences.
Stores call `bridge` for backend actions and delegate business rules to `domain`.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `accounts.appSwitch.test.ts` | Test | Switching the Antigravity app's account: a closed app switches at once, a running one switches in place without asking, one that cannot asks first and changes nothing until the user agrees, a failure is reported in the backend's words and the accounts are read again, and a second request during one is ignored. | — |
| `accounts.singleRefresh.test.ts` | Test | Refreshing one account: the account stays named through the progress, and the outcome is told for that account alone (done, to sign in again, could not be read, the core failed; nothing for an account removed meanwhile), also for a check that waited behind a full refresh, which is told apart from that full refresh. | — |
| `accounts.test.ts` | Test | Account store tests covering loading, putting an account in a rotation group (the stored name is shown, a refused one is reported), removal, country page launch, active/yield-gated quota refreshes, and post-login account checks queued behind a running refresh. | — |
| `accounts.ts` | Core | Accounts Zustand store managing snapshot (reloaded one read at a time, so answers cannot finish out of order), account colors, window-focus gating, rotation group changes (`setRotationGroup` shows the group the core stored), full or single-account refresh orchestration (a single account's refresh stays named through the progress and tells its outcome for that account alone), `verifyAccount` checks that wait behind a running refresh, and `switchApp`, which makes the Antigravity app use an account (a running app switches in place) and opens the confirmation instead when it cannot and has not been agreed to quit. | ✅ |
| `appAuto.test.ts` | Test | The task that switches the Antigravity app: started from the first read of the accounts that names a group, once however often asked, stopped for good when the group is cleared or gone, a refused group shown, `switched` and `stuck` shown (the accounts read again after a switch), a task that ends by itself started again after a doubling wait capped at ten minutes (the waits start over after a healthy run) with the user told only at the first failure of a streak, a failed start shown and retried, a stop that came during the start honored, and a new default proxy starting the running task over. | — |
| `appAuto.ts` | Core | Antigravity app auto-switch store: choosing the rotation group the app switches within (saved through the bridge, shown in the snapshot) and keeping the background task started while a group is chosen — stopped when it is cleared, started over for a new proxy, restarted after a growing wait when it ends by itself, telling the user once per streak of failures — and telling the user what it reports. | ✅ |
| `commands.test.ts` | Test | User command tests for launch, close, quit, resume (on another account; a session saved as rotating in the whole pool continues in the group `默认`), default proxy updates, and menu actions. | — |
| `commands.ts` | Core | Unified action handlers triggered by menus, shortcuts, and buttons (new/resume/close session, default proxy sync — which also starts the app's running auto-switch task over —, in-app updates and their release notes, dialogs, quit confirmation). | ✅ |
| `prefs.test.ts` | Test | Local preference tests: a bare `auto` in the last launch choice and in the saved sessions is read as `auto:默认` while accounts, groups and no choice stay as they are, the next save writes that spelling, and a damaged session list is dropped altogether. | — |
| `prefs.ts` | Helper | Safe `localStorage` persistence for launch choices, default & recent proxies, account colors, sidebar width, collapse/compact flags, session tabs, and terminal appearance; corrupt values fall back cleanly, and a bare `auto` saved as an account target (last launch choice, saved session) is read as `auto:默认`. | ✅ |
| `sessions.test.ts` | Test | Session store tests for startup, terminal linking, switching, session proxy propagation, persistence, restart restoration (a session keeps rotating in its group), and auto-rotation updates. | — |
| `sessions.ts` | Core | Sessions Zustand store managing active tab list, startup, per-session proxy propagation, restoration on reload, backend status/exit events, and terminal lifecycle. | ✅ |
| `ui.ts` | Core | UI Zustand store tracking modal stack (including the Antigravity switch confirmation), toast queue, default proxy, startup readiness, and workspace stage dimensions. | ✅ |
| `useNow.ts` | Helper | Periodic clock hook keeping relative timestamps and reset countdowns live. | ✅ |
| `wiring.test.ts` | Test | Integration tests for startup health checks (including repairing a broken hook at boot before anything is shown, and keeping the banner only when the repair did not take or did not verify), default proxy boot sync, hook repair by hand, event listeners (a session reporting that a quota ran out makes the accounts be read again, once per report), refresh timers, periodic/focus update checks (a failed check retrying on the next focus after a short interval, an answered one waiting out the full cooldown), and the manual update check's three outcomes. | — |
| `wiring.ts` | Core | Connects frontend stores to backend event streams (the app auto-switch task follows the group in the snapshot, from the first read on; a session that reports a quota running out makes the accounts be read again at once), initial checks (a missing agy stops the start and names where it was looked for), boot default proxy sync, foreground refresh/update timers, and the hook being required for automatic rotation: repaired silently at boot and verified by a second health check, with the banner left only when the repair did not take; update checks report whether the backend answered so a failed check is retried on the next focus after a short interval instead of waiting out the full cooldown, and a manual check from About that reports its outcome out loud (up to date, a re-shown dismissed release, or why it failed). | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/domain`](../domain/_ARCH.md), [`desktop/src/terminal`](../terminal/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/components/ui`](../components/ui/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `react`, `zustand`
