# dialogs — Modal Dialogs

> Overall Architecture: [ARCHITECTURE.md](../../../../ARCHITECTURE.md) · Parent Module: [components — UI Components](../_ARCH.md)

## Overview

Modal dialogs for starting sessions, managing accounts, signing in new accounts, viewing app info, reading what a new version changes, and confirming destructive actions.
New Session dialogs delegate account/model compatibility rules to `domain` so only valid combinations can launch.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `AboutDialog.test.tsx` | Test | About dialog opening from sidebar footer, version/author metadata, external GitHub/X links, and closing. | — |
| `AboutDialog.tsx` | Helper | About modal showing app version, author credits, open-source license, and clickable browser links. | ✅ |
| `AccountCard.app.test.tsx` | Test | The Antigravity app on the account cards: the in-use tag on the account it is signed in with, the switch on every other account it can use, nothing at all where it cannot be switched, one-click switching of a closed app, the confirmation (cancel changes nothing, agree quits and switches) for a running app, and the spent-quota note only on the account the app uses. | — |
| `AccountCard.tsx` | Core | Account card displaying subscription tier (`Ultra`/`Pro`/`Free`), region warnings, the Antigravity in-use tag, Gemini 4 Neon/Carbon badges, dual family quotas (hovering a window the report leaves out says so), rotation toggle, per-card refresh, switching the Antigravity app to the account, Google verification link, re-login, and removal. | ✅ |
| `AccountChoice.test.tsx` | Test | Account radio list tests covering quota-first order for the chosen model family, arrow-key navigation in the shown order, and auto rotation starting on the same account whatever the shown order. | — |
| `AccountChoice.tsx` | Core | Radio list for choosing Auto-rotation or a specific account in New Session, listing accounts that still have quota in the chosen model's family first (auto rotation's starting account is picked from the unordered list) and showing dual-family quotas (dimming the inactive pool when a model family is chosen), tiers, and Gemini 4 badges and disabling incompatible accounts with reasons. | ✅ |
| `AccountsDialog.test.tsx` | Test | Account Management modal tests covering tiers, quotas, the hover note on a window the report leaves out, quota-first card order, per-account models, rotation toggles, removal confirmation, single-card refresh, and `verify_url` actions. | — |
| `AccountsDialog.tsx` | Core | Account Management modal housing the summary bar, default proxy bar, account card list with accounts that have quota left first, full refresh, and Add Account button. | ✅ |
| `AddAccountDialog.test.tsx` | Test | Add Account OAuth onboarding tests covering login links, browser-launch fallback, cancellation, and modal stack behavior. | — |
| `AddAccountDialog.tsx` | Core | Add Account modal guiding browser Google OAuth, displaying login URLs, submitting authorization codes, and reporting results. | ✅ |
| `AppAccount.tsx` | Helper | The Antigravity-app parts of an account card: the in-use tag on the account the app is signed in with, the note when that account's quota is spent, and the button that makes the app use the account (all absent where the app cannot be switched from here). | ✅ |
| `ConfirmDialogs.tsx` | Helper | Confirmation modals before closing active sessions, quitting and reopening a running Antigravity to switch its account, quitting the application, or restarting to apply an update while sessions run. | ✅ |
| `DefaultProxyBar.tsx` | Helper | Collapsible default proxy editor for account management and zero-account onboarding without TUN mode. | ✅ |
| `DirectoryField.tsx` | Helper | Working directory input combining free text, native folder picker, and recent directory pills (locked when fixed). | ✅ |
| `ModelField.tsx` | Core | Model selector grouped by family showing model badges (`New` / `Leaving Soon`), supporting account counts, default fallback notes, and pinned read-only state. | ✅ |
| `NewSessionDialog.models.test.tsx` | Test | Model selector compatibility tests: candidate filtering, shared-quota notices, unsupported fallback, and unknown-catalog handling. | — |
| `NewSessionDialog.test.tsx` | Test | New Session flow tests: directory/account constraints, proxy validation/persistence, remembered preferences, retry on launch errors, and conversation continuation. | — |
| `NewSessionDialog.tsx` | Core | New Session modal coordinating directory, account, model, optional proxy, and recent conversation selection before launching. | ✅ |
| `ProxyField.tsx` | Helper | Optional per-session proxy input with validation, recent proxy chips, clear action, and sync-to-default toggle. | ✅ |
| `RecentConversationPicker.tsx` | Helper | Searchable picker of recent `agy` conversations inside New Session for resuming prior context. | ✅ |
| `ReleaseNotesDialog.test.tsx` | Test | Release notes modal tests: headings, list items, bold text and code render as text, markup and links in the notes never become elements, GitHub shortcut, and closing. | — |
| `ReleaseNotesDialog.tsx` | Core | Modal showing a new version's release notes in the app (read through `domain/releaseNotes`), with a shortcut to the release page on GitHub. | ✅ |
| `useAddAccountFlow.ts` | Core | Hook managing a single OAuth onboarding attempt: launching, tracking streaming events, cancelling cleanly when closed, and checking the added account's quota at once. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../../bridge/_ARCH.md), [`desktop/src/components/ui`](../ui/_ARCH.md), [`desktop/src/domain`](../../domain/_ARCH.md), [`desktop/src/state`](../../state/_ARCH.md)
- Used by: [`desktop/src/components`](../_ARCH.md), [`desktop/src/test`](../../test/_ARCH.md)
- External libraries: `react`
