# test — Frontend Test Support

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Vitest global setup, mock backend harness installation & reset utilities, headless terminal doubles, and shared helpers for New Session and Account Management dialog tests.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `accountsDialog.tsx` | Helper | Opens the Account Management dialog on a mock bridge and finds an account's card, shared by its test suites. | — |
| `fakeTerminal.ts` | Helper | In-memory `ManagedTerminal` test double capturing terminal writes, visibility, GPU switches, and lifecycle events. | — |
| `harness.ts` | Helper | Installs `createMockBridge` into the app and cleanly resets Zustand stores (the Antigravity app's auto-switch store included) between tests. Also resets the terminal, migration and network proxy stores, and can make the app believe it runs on a Mac for one test. Also resets the usage store. | — |
| `newSessionDialog.tsx` | Helper | Shared rendering helpers and DOM queries used across New Session test suites. | — |
| `sessionStatus.ts` | Helper | The status report of a running auto-rotating session signed in as an account, and a session holding a given count of tokens of context, shared by the session store's and the context's test suites. | — |
| `settingsDialogs.tsx` | Helper | Shows the dialog host on a simulated machine and opens the terminal settings or the move from the other tool, shared by their test suites. | — |
| `setup.ts` | Helper | Global Vitest jsdom setup providing canvas, `matchMedia`, and `ResizeObserver` shims. | — |
| `usageFactory.ts` | Helper | Usage reports built from the few numbers a test cares about, with fixed dates, accounts with four fixed windows, sensible defaults for the rest, and a three-day history of three models and attributed/unattributed accounts. | — |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md), [`desktop/src/terminal`](../terminal/_ARCH.md)
- Used by: None
- External libraries: `@testing-library/react`, `@testing-library/user-event`, `vitest`
