# dialogs — Modal Dialogs

> Overall Architecture: [ARCHITECTURE.md](../../../../ARCHITECTURE.md) · Parent Module: [components — UI Components](../_ARCH.md)

## Overview

Modal dialogs for starting sessions, managing accounts, signing in new accounts, viewing app info, reading what a new version changes, and confirming destructive actions.
New Session dialogs delegate account/model compatibility rules to `domain` so only valid combinations can launch.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `AboutDialog.test.tsx` | Test | About dialog opening from sidebar footer, version/author metadata, external GitHub/X links, and closing; the official agy CLI version block (up to date, a manual `agy update` with its command copied, agy updating itself, the newest version unknown, and a failed check); and the manual app-update check from About (a release found, already up to date). | — |
| `AboutDialog.tsx` | Helper | About modal showing app version with a manual check-for-update button beside it, the official agy CLI version with its update prompt (a copyable `agy update` only when agy will not update itself, otherwise noting agy updates itself; unknown parts said plainly) and a recheck, author credits, open-source license, and clickable browser links. | ✅ |
| `AccountCard.app.test.tsx` | Test | The Antigravity app on the account cards: the in-use tag on the account it is signed in with, the switch on every other account it can use, nothing at all where it cannot be switched, one-click switching of a closed app and of a running one in place, the confirmation (cancel changes nothing, agree quits and switches) for a running app that cannot be switched in place, and the spent-quota note only on the account the app uses. | — |
| `AccountCard.tsx` | Core | Account card displaying subscription tier (`Ultra`/`Pro`/`Plus`/`Free`), region warnings, the Antigravity in-use tag, Gemini 4 Neon/Carbon badges, dual family quotas (hovering a window the report leaves out says so), rotation group picker, per-card refresh, switching the Antigravity app to the account, Google verification link, re-login, and removal. | ✅ |
| `AccountChoice.test.tsx` | Test | Account radio list tests covering quota-first order for the chosen model family, arrow-key navigation in the shown order, one auto-rotation choice per rotation group starting on the same account whatever the shown order, and a group that cannot start (too few accounts, none usable, none that has the model once it is fixed). | — |
| `AccountChoice.tsx` | Core | Radio list for choosing an auto-rotation choice per rotation group (saying where it starts) or a specific account in New Session, listing accounts that still have quota in the chosen model's family first (auto rotation's starting account is picked from the unordered list) and showing dual-family quotas (dimming the inactive pool when a model family is chosen), tiers, and Gemini 4 badges and disabling incompatible accounts with reasons. | ✅ |
| `AccountsDialog.groups.test.tsx` | Test | Rotation groups on the account cards: the group shown on each card, choosing one, making one, leaving, the name length, giving a new one up, a save that fails, and an account that cannot be used now. | — |
| `AccountsDialog.refresh.test.tsx` | Test | The Account Management modal while the quota refreshes: the footer naming the account whose card is refreshed with the refresh-all button waiting without spinning, a full refresh keeping the note with that button spinning, and both back to normal when it ends. | — |
| `AccountsDialog.test.tsx` | Test | Account Management modal tests covering tiers, quotas, the hover note on a window the report leaves out, quota-first card order, per-account models, removal confirmation, single-card refresh, and `verify_url` actions. | — |
| `AccountsDialog.tsx` | Core | Account Management modal housing the summary bar, the note on what rotation groups do, default proxy bar, the Antigravity app's auto-switch bar, account card list with accounts that have quota left first, full refresh (its button spins only for a full refresh; when one account alone is refreshed the footer names it), and Add Account button. | ✅ |
| `AddAccountDialog.test.tsx` | Test | Add Account OAuth onboarding tests covering login links, browser-launch fallback, cancellation, modal stack behavior, and the new account joining or starting a rotation group right away. | — |
| `AddAccountDialog.tsx` | Core | Add Account modal guiding browser Google OAuth, displaying login URLs, submitting authorization codes, reporting results, and letting a new account join a rotation group on the spot. | ✅ |
| `AppAccount.tsx` | Helper | The Antigravity-app parts of an account card: the in-use tag on the account the app is signed in with, the note when that account's quota is spent, and the button that makes the app use the account (all absent where the app cannot be switched from here). | ✅ |
| `AppAutoBar.test.tsx` | Test | The Antigravity app's auto-switch setting: off to begin with and offering only the groups with at least two accounts, choosing a group starts the task and clearing it stops the task, nothing can be changed while a choice is being saved, what it takes when no group has two accounts, a chosen group down to one account kept in view with its reason, and absent where the app cannot be switched (but present for a group still chosen, so it can be turned off). | — |
| `AppAutoBar.tsx` | Core | The Antigravity app's auto-switch bar of Account Management: one select among the rotation groups that can switch (no group means no automatic switching) with a hint saying what happens or what is missing; shown only where the app can be switched from here, or while a group is still chosen. | ✅ |
| `ConfirmDialogs.tsx` | Helper | Confirmation modals before closing active sessions, quitting and reopening a running Antigravity (only when it cannot switch in place) to switch its account, quitting the application, or restarting to apply an update while sessions run. | ✅ |
| `DefaultProxyBar.tsx` | Helper | Collapsible default proxy editor for account management and zero-account onboarding without TUN mode. | ✅ |
| `DirectoryField.tsx` | Helper | Working directory input combining free text, native folder picker, and recent directory pills (locked when fixed). | ✅ |
| `GroupPicker.tsx` | Core | Picker of an account's rotation group: no group (not in rotation), a group in use, or a new one typed in place (the core checks the name and answers with the one stored; a name that cannot be saved stays in the field with the reason). Shared by the account card and the add-account result. | ✅ |
| `ModelField.tsx` | Core | Model selector grouped by family showing model badges (`New` / `Leaving Soon`), supporting account counts, default fallback notes, and pinned read-only state. | ✅ |
| `NewSessionDialog.groups.test.tsx` | Test | Starting on a rotation group: opening on the group chosen last time (a stored bare `auto` means the group `默认`) or the first that can start, moving between groups, and not starting on a group of one account or while no account is in a group. | — |
| `NewSessionDialog.models.test.tsx` | Test | Model selector compatibility tests: candidate filtering for an account and for a rotation group, shared-quota notices, unsupported fallback, and unknown-catalog handling. | — |
| `NewSessionDialog.test.tsx` | Test | New Session flow tests: directory/account constraints, proxy validation/persistence, remembered preferences (an account that cannot be used any more is not kept), retry on launch errors, and conversation continuation. | — |
| `NewSessionDialog.tsx` | Core | New Session modal coordinating directory, account (or rotation group), model, optional proxy, and recent conversation selection before launching. | ✅ |
| `ProxyField.tsx` | Helper | Optional per-session proxy input with validation, recent proxy chips, clear action, and sync-to-default toggle. | ✅ |
| `RecentConversationPicker.tsx` | Helper | Searchable picker of recent `agy` conversations inside New Session for resuming prior context. | ✅ |
| `ReleaseNotesDialog.test.tsx` | Test | Release notes modal tests: headings, list items, bold text and code render as text, markup and links in the notes never become elements, GitHub shortcut, and closing. | — |
| `ReleaseNotesDialog.tsx` | Core | Modal showing a new version's release notes in the app (read through `domain/releaseNotes`), with a shortcut to the release page on GitHub. | ✅ |
| `useAddAccountFlow.ts` | Core | Hook managing a single OAuth onboarding attempt: launching, tracking streaming events, cancelling cleanly when closed, and checking the added account's quota at once. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../../bridge/_ARCH.md), [`desktop/src/components/ui`](../ui/_ARCH.md), [`desktop/src/domain`](../../domain/_ARCH.md), [`desktop/src/state`](../../state/_ARCH.md)
- Used by: [`desktop/src/components`](../_ARCH.md), [`desktop/src/test`](../../test/_ARCH.md)
- External libraries: `react`
