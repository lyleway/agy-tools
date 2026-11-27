# components — UI Components

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Sidebar, workspace stage, tray popover, native ACP chat views (`chat/`), multimodal composer (`composer/`), modals (`dialogs/`), and shared primitives (`ui/`).
Components read `state` and `domain`, calling `bridge` directly only for lightweight UI queries or one-shot actions.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `AccountRow.tsx` | Core | Sidebar account row highlighting the active session account with live activity wave bars, 5h & weekly family quotas, reset countdowns, and unavailability reasons. | ✅ |
| `AccountsPanel.test.tsx` | Test | Sidebar account overview tests covering dual-window quotas, countdowns, tooltips, unavailability/stale notices, refresh, and opening account management. | — |
| `AccountsPanel.tsx` | Core | Sidebar footer account summary: collapsible single-line summary expanding to per-account family details, freshness, manual refresh, and Account Management access. | ✅ |
| `BootScreen.tsx` | Helper | Startup splash screen showing progress or actionable blocking errors with retry. | ✅ |
| `DialogHost.tsx` | Core | Modal stack renderer isolating interaction to the topmost dialog. | ✅ |
| `EmptyStage.tsx` | Helper | Empty workspace onboarding guiding the user to add an account, start a new session, or jump straight to continuing recent history conversations. | ✅ |
| `HookBanner.tsx` | Helper | Banner alerting when `agy-auto` hooks are missing with a one-click enable action. | ✅ |
| `SessionBanner.test.tsx` | Test | Session recovery banner tests validating quota exhaustion, connection diagnostics, and proxy-preserving actions. | — |
| `SessionBanner.tsx` | Core | Contextual session banner shown on quota exhaustion, connection errors, startup failure, or completion with quick recovery actions preserving session proxy across switch/reconnect/retry. | ✅ |
| `SessionHeader.tsx` | Core | Active session header displaying title, live state badge, directory copy chip, clickable live account switcher, real-time active model chip, masked proxy chip, UI appearance switcher, and close action. | ✅ |
| `SessionList.tsx` | Core | Sidebar session list with account avatar, session title, active badge, working directory, rotation mode, switching, and closing. | ✅ |
| `SessionStateBadge.tsx` | Core | Active execution badge rendering animated three-bar wave indicators solely while executing or switching accounts (omitted during setup, idle prompt wait, or exit). | ✅ |
| `Sidebar.tsx` | Core | Left navigation sidebar with New Session action, session list, account summary panel, version/about footer, and draggable resize splitter. | ✅ |
| `Stage.tsx` | Core | Right main workspace rendering hook/update banners, active session header/banner, and native `ChatWorkspace` tabs (visible for active tab only) or empty state. | ✅ |
| `TrayAccountCard.tsx` | Core | Collapsible tray account card displaying slot indicator, tier/Gemini 4 badges, 5h/weekly quota bars, stale/verify notices, and single-account refresh action. | ✅ |
| `TrayPopover.test.tsx` | Test | Menu bar tray popover tests covering slot display, collapsible cards, per-card refresh, verify links, and cooldown-gated auto-refresh. | — |
| `TrayPopover.tsx` | Core | System tray popover syncing persisted default proxy on open and displaying active Keychain slot, account cards, update jump action, and open-window actions. | ✅ |
| `UpdateBanner.test.tsx` | Test | In-app updater banner tests covering one-click download, idle vs active-session restart confirmation, and failure retry fallback. | — |
| `UpdateBanner.tsx` | Core | Top workspace banner displaying new GitHub Releases and driving one-click download, verification, and safe restart updates. | ✅ |
| `chat/` | Submodule | `chat` — Native ACP conversation UI: `ChatWorkspace`, `ChatTimeline` (memoized rows + rAF sticky scroll), `ChatSearchBar`, `MarkdownView` (AST + code copy), `DiffView` (memoized LCS diff), `ThinkingBlock`, `ToolCallCard`, `PermissionCard`, `ElicitationCard`, and `ChatComponents.test.tsx`. | — |
| `composer/` | Submodule | `composer` — Multimodal native input suite: `ChatComposer` (native edits + throttled `@` lookup), `attachmentHelpers` (10 MB image guard + native/browser attachment builders), `AttachmentBar`, `AutocompleteMenu`, `ComposerControls` (model/thought/mode/token meter), and `ChatComposer.test.tsx`. | — |
| `dialogs/` | Submodule | `dialogs` — Modal dialogs for New Session, Account Management, Add Account, About, and confirmation prompts. | [_ARCH.md](dialogs/_ARCH.md) |
| `ui/` | Submodule | `ui` — Pure presentational primitives (`Button`, `Dialog`, `Icon`, `Switch`, `QuotaBar`, `Avatar`, `TierBadge`, `Gemini4Badge`, `Toasts`). | [_ARCH.md](ui/_ARCH.md) |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/components/dialogs`](dialogs/_ARCH.md), [`desktop/src/components/ui`](ui/_ARCH.md), [`desktop/src/domain`](../domain/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md)
- External libraries: `marked`, `react`
