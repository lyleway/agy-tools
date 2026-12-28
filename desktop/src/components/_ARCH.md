# components — UI Components

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Sidebar, workspace stage, and session UI components, with modal dialogs in `dialogs/` and reusable controls in `ui/`.
Components read `state` and `domain`, calling `bridge` directly only for one-shot actions (adding accounts, directory picking, quitting, installing hooks, retrying startup).

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `AccountRow.tsx` | Core | Sidebar account row highlighting the active session account with live activity wave bars, the rotation group the account is in, 5h & weekly family quotas, reset countdowns (hovering a window the report leaves out says so), a renewal reminder badge (tomorrow, today or overdue) in both ordinary and compact rows, and unavailability reasons (an account Google asks to verify says so and points to the account manager, where the verify action lives); its hover tooltip also carries the account's local subscription summary and renewal reminder when one is filled in. | ✅ |
| `AccountsPanel.refresh.test.tsx` | Test | The sidebar account overview while the quota refreshes: one account named in the footer with the refresh-all button waiting without spinning, a full refresh counted with that button spinning, and both back to normal when it ends. | — |
| `AccountsPanel.test.tsx` | Test | Sidebar account overview tests covering dual-window quotas, the in-use indicator (only while the agent or a subagent works), countdowns, tooltips (a window's reset time, a window the report leaves out, an account's subscription summary), renewal reminder badges in ordinary and compact rows with overdue tone, unavailability/stale notices, quota-first and weekly-reset-time ordering (including windows resetting with the clock), the remembered sort toggle updating the tray, refresh, and opening account management. | — |
| `AccountsPanel.tsx` | Core | Sidebar footer account summary: collapsible single-line summary expanding to per-account family details in the chosen order (quota left first, or weekly reset time soonest first), freshness, manual refresh (the refresh-all button spins only for a full refresh; when one account alone is refreshed the footer names it), the sort toggle, and Account Management access. | ✅ |
| `AccountSortToggle.tsx` | Core | Toggle between quota-first display order and weekly reset time order; remembers the choice, reflects it with pressed state, and syncs the native tray menu. | ✅ |
| `BootScreen.tsx` | Helper | Startup splash screen showing progress or actionable blocking errors with retry. | ✅ |
| `ContextCard.tsx` | Core | The card the context chip opens: the tokens in use against the length `agy` compacts at with the share beside them, a bar to that length (what lies beyond it in red), how far the conversation is from it or past it, the share of the model's whole window, and a note on when `agy` compacts. | ✅ |
| `ContextChip.test.tsx` | Test | The context chip: the share beside a ring coloured by how full it is, the card of figures opened and closed by clicks, Escape, a press outside and the window losing focus (a press inside leaves it open), how far past the length is said without holding the share to 100, the card at the length, without a model window, and in words with nothing to look up. | — |
| `ContextChip.tsx` | Core | The chip in the session header: a ring and the share of the length `agy` compacts at, yellow and red as it fills; a click opens `ContextCard`. | ✅ |
| `DialogHost.tsx` | Core | Modal stack renderer isolating interaction to the topmost dialog. | ✅ |
| `EmptyStage.tsx` | Helper | Empty workspace onboarding guiding the user to add an account or start a new session. | ✅ |
| `HookBanner.tsx` | Helper | Banner alerting when `agy-auto` hooks are missing with a one-click enable action. | ✅ |
| `MigrationBanner.test.tsx` | Test | The offer to move from the other tool: naming the accounts that can come over, opening the plan, turned off for good with a pointer to where it can be found later, absent once declined, where the other tool left nothing, or once the move is done. | — |
| `MigrationBanner.tsx` | Helper | Banner offering the move from the other tool once, with a way to the plan and a “not again”. | ✅ |
| `PopoverAccountCard.tsx` | Core | One account card of the tray popover: tier, Gemini 4, renewal reminder and rotation group badges, collapsible dual-window family quotas with reset countdowns (hovering a window the report leaves out says so), and refresh, verify, and re-login actions. | ✅ |
| `SessionBanner.test.tsx` | Test | Session banner tests covering the hidden banner of a healthy session, a running session's failed-swap notice, account switch and accounts dialog on a 401 auth failure, one-click reconnect and dismissal on a network failure, and the session proxy kept across both. | — |
| `SessionBanner.tsx` | Core | Contextual session banner shown on quota exhaustion, connection errors, a running session's failed-swap notice, startup failure, or completion with quick recovery actions preserving session proxy across switch/reconnect/retry. | ✅ |
| `SessionHeader.tsx` | Core | Active session header displaying title, live state badge, directory, the context chip (first among the chips, while the session runs and `agy` has said its length), clickable mid-session account switcher chip (a running session opens the in-place swap picker; an ended one reopens the conversation on another account through the new-session dialog; held while a turn or a switch is under way, with its own hint when the session waits for the user), how the session is run (pinned, or rotating in which group), model name, credential-masked proxy chip, theme switcher, and close action. | ✅ |
| `SessionList.test.tsx` | Test | The ring of the context in the session list: shown only once the context asks for attention (from six tenths of the length `agy` compacts at), with its words for assistive technology, and left out for a session that is not running. | — |
| `SessionList.tsx` | Core | Sidebar session list with account avatar, session title, active badge, working directory, rotation mode (and the group it rotates in), the ring of a conversation that is getting full, switching, and closing. | ✅ |
| `SessionStateBadge.tsx` | Core | Session state badge: animated three-bar waves while the agent or a subagent works or accounts switch, a coloured dot (with its word, also in the list) while the session waits for an approval, an answer or a review or failed; nothing during setup, idle, or exit. | ✅ |
| `SessionStateBadge.test.tsx` | Test | The badge for every activity: nothing when idle, starting or ended, waves while working (word in the header only), the subagent count, and the dot with its word in both places for a session that waits for the user or failed. | — |
| `SessionHeader.test.tsx` | Test | The account chip: offered for an in-place swap when idle or after an error, reopening the terminal when the session ended, held while a reply is under way or the session waits for the user (each with its hint) and before the conversation begins, and the state shown beside the title. The context chip: leading the chips for a running session, left out until `agy` has said the length or once the session is not running, and its card shut when the header turns to another session. | — |
| `Sidebar.test.tsx` | Test | The terminal settings and usage statistics entries in the sidebar foot: each opens its dialog on a Mac (the usage one starting a reading) and is absent elsewhere. | — |
| `Sidebar.tsx` | Core | Left navigation sidebar with New Session action, session list, account summary panel, version/about footer, and draggable resize splitter. On macOS the footer also opens the usage statistics and the terminal settings. | ✅ |
| `Stage.tsx` | Core | Right main workspace rendering the hook banner, active session header/banner, and all managed terminals (visible for active tab only) or empty state. Also the migration offer. | ✅ |
| `TerminalHost.test.tsx` | Test | Terminal component tests for focus management, background sizing, search, scroll-to-bottom, context menu, and themes. | — |
| `TerminalHost.tsx` | Core | Per-session terminal container integrating search bar, jump-to-bottom, clear, context menu (including the GPU acceleration switch), theme syncing, visibility reporting for GPU drawing, and ResizeObserver fitting. | ✅ |
| `TerminalContextMenu.tsx` | Helper | Terminal context menu providing copy, paste, select-all, find, clear, and a GPU acceleration toggle. | ✅ |
| `TerminalSearchBar.tsx` | Helper | Floating search bar inside the terminal supporting match navigation and `Esc` focus return. | ✅ |
| `TrayPopover.test.tsx` | Test | Menu bar tray popover tests covering slot display, collapsible cards, renewal reminder badges that survive collapse, quota-first and weekly-reset-time card order, per-card refresh (the footer names the account; the refresh-all button spins only for a full refresh), verify links, the hover note on a window the report leaves out, and cooldown-gated auto-refresh. | — |
| `TrayPopover.tsx` | Core | macOS menu bar tray popover displaying the active Keychain slot and one `PopoverAccountCard` per account in the chosen order (quota left first or weekly reset time soonest first), full refresh, the update jump action, and open-window actions. | ✅ |
| `UpdateBanner.test.tsx` | Test | In-app updater banner tests covering one-click download, idle vs active-session restart confirmation, failure retry fallback, and the release notes entry (in the app, or the release page when there are none). | — |
| `UpdateBanner.tsx` | Core | Top workspace banner displaying new GitHub Releases, offering their notes in the app, and driving one-click download, verification, and safe restart updates. | ✅ |
| `dialogs/` | Submodule | `dialogs` — Modal dialogs for New Session, Account Management, Add Account, terminal settings, moving from the other tool, About, release notes, and confirmation prompts. | [_ARCH.md](dialogs/_ARCH.md) |
| `ui/` | Submodule | `ui` — Pure presentational primitives (`Button`, `Dialog`, `Icon`, `Pill`, `FlowState`, `QuotaBar`, `Avatar`, `TierBadge`, `Gemini4Badge`, `ContextRing`, `Toasts`). | [_ARCH.md](ui/_ARCH.md) |
| `usage/` | Submodule | `usage` — The parts of the usage panel: period switch, summary, account table, chart, models, heatmap and notes. | [_ARCH.md](usage/_ARCH.md) |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/components/dialogs`](dialogs/_ARCH.md), [`desktop/src/components/ui`](ui/_ARCH.md), [`desktop/src/components/usage`](usage/_ARCH.md), [`desktop/src/domain`](../domain/_ARCH.md), [`desktop/src/platform`](../platform/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md), [`desktop/src/terminal`](../terminal/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md)
- External libraries: `react`
