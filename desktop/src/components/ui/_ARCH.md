# ui — Shared UI Primitives

> Overall Architecture: [ARCHITECTURE.md](../../../../ARCHITECTURE.md) · Parent Module: [components — UI Components](../_ARCH.md)

## Overview

Business-agnostic UI building blocks shared across views and dialogs: buttons, modal frames, icons, status pills, flow notices, quota bars, avatars, badges, and toast notifications.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `Avatar.tsx` | Helper | Account avatar circle displaying initial letter over the account's assigned deterministic color. | ✅ |
| `BrandMark.tsx` | Helper | Vector brand emblem matching the app icon for empty workspace and onboarding screens. | ✅ |
| `Button.tsx` | Helper | Styled button primitive supporting primary/ghost/small variants and leading icons. | ✅ |
| `Dialog.test.tsx` | Test | Modal container tests verifying focus trap, Tab cycling, backdrop dismissal, and required-flow locking. | — |
| `Dialog.tsx` | Helper | Standard modal shell with title bar, footer actions, Escape/backdrop handling, and focus management across stacked modals. | ✅ |
| `FlowState.tsx` | Helper | Centered notices of a multi-step flow inside a dialog: what is being done (`FlowBusy`) and how it ended (`FlowOutcome`), shared by the add-account and migration flows. | ✅ |
| `Gemini4Badge.tsx` | Helper | Unified badge indicating Gemini 4 Neon and Gemini 4 Carbon availability across cards and pickers (hidden when unknown). | ✅ |
| `Icon.tsx` | Helper | Inline SVG icon set used throughout the UI. | ✅ |
| `Pill.tsx` | Helper | One-word status pill toned good, warning, info or neutral. | ✅ |
| `QuotaBar.tsx` | Helper | Color-coded remaining quota progress bar styled by threshold and health state. | ✅ |
| `Spinner.tsx` | Helper | Compact spinning loading indicator. | ✅ |
| `TierBadge.tsx` | Helper | Unified subscription badge rendering `Ultra`, `Pro`, `Plus`, or `Free` consistently wherever accounts appear (hidden when unknown). | ✅ |
| `Toasts.tsx` | Helper | Dismissible toast notification stack driven by UI store state. | ✅ |
| `WaveBars.tsx` | Helper | Three-bar staggered equalizer animation marking actively executing sessions and accounts. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/domain`](../../domain/_ARCH.md), [`desktop/src/state`](../../state/_ARCH.md)
- Used by: [`desktop/src`](../../_ARCH.md), [`desktop/src/components`](../_ARCH.md), [`desktop/src/components/dialogs`](../dialogs/_ARCH.md), [`desktop/src/components/usage`](../usage/_ARCH.md)
- External libraries: `react`
