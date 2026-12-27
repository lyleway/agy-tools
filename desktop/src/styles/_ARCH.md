# styles — Global Stylesheets

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Ordered global CSS stylesheets imported in sequence by `main.tsx`: design tokens and base rules first, shared UI primitives second, and feature-specific layouts last.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `about.css` | Helper | The About dialog: the hero with the version, the command-line tool's status row and the facts and links list. | — |
| `account-subscription.css` | Helper | The subscription and payment panel inside an account card: tinted badge and summary tokens, due countdown pills in muted/warn/low tones, card label chip, in-card editing grid with compact inputs and responsive two-column fallback. | — |
| `account-rows.css` | Helper | The rows of the sidebar's account summary: name, rotation group, renewal reminder pill, notes, and the quota windows with their bars. | — |
| `accounts.css` | Helper | Account cards, badge pills (including the renewal reminder pill), the rotation group picker, the Antigravity app's auto-switch bar, the experimental quota-estimate strip on account cards, and Account Management dialog styles. | — |
| `base.css` | Helper | Global base typography, reset rules, and top-level flex layout. | — |
| `context.css` | Helper | The context of a session: the ring, the header chip's share, the card of figures behind it (the bar to the length `agy` compacts at, its rows and note), and the ring in the session list. | — |
| `dialog.css` | Helper | Shared modal dialog container, backdrop, header/footer, and form field styles. Also the footer button that sits at the start. | — |
| `dialogs.css` | Helper | Dialog-specific styling for the boot splash, the New Session pickers (directory, recent conversations, choices), Account Choice cards, notices and the sign-in steps. | — |
| `proxy.css` | Helper | The network proxy's way choice and the checkbox that makes a session's proxy the network proxy. | — |
| `release-notes.css` | Helper | Release notes dialog text: headings, lists, bold text, and inline code. | — |
| `setting-bar.css` | Helper | The one-line setting in a dialog (what it is now and the way to change it) and its editing form, shared by the network proxy and the Antigravity auto-switch. | — |
| `sidebar.css` | Helper | Left sidebar, the session list, the account summary panel's frame, and the footer with the usage statistics, terminal settings and about entries. | — |
| `stage.css` | Helper | Main workspace stage, empty guide, banners, and terminal container styles. | — |
| `terminal.css` | Helper | Terminal settings sections and switch rows, and the move from the other tool: account list, bullet lists, and the accounts-only choice. | — |
| `tokens.css` | Helper | CSS custom properties defining dark base palette and system-aware light-mode overrides. | — |
| `tray.css` | Helper | Compact menu bar tray popover window layout, cards, badges (including the renewal reminder pill), and action pills. | — |
| `ui.css` | Helper | Reusable UI primitive styles for buttons, spinners, quota bars, and avatars. Also the one-word status pill. | — |
| `usage-accounts.css` | Helper | The usage panel's account table: fixed account and window columns, avatar and alias identity, tabular right-aligned numbers, muted unused dashes, the unattributed row divider, and compact explanatory notes. | — |
| `usage-quota.css` | Helper | The usage panel's experimental quota-estimate card: fixed model/weight/window columns, tabular right-aligned raw estimates, experimental pill, and compact explanatory notes. | — |
| `usage-cards.css` | Helper | The usage panel's cards: the chart (gridlines, bars that rise, a hover column per bar), the model list with its family colours, and the activity heatmap with its facts. | — |
| `usage.css` | Helper | The usage panel's palette in both themes, the toolbar with the period switch and its sliding thumb, the warning for conversations not read yet, the summary (a large number beside four indicators, the composition bar with its legend), the notes, the footer's cost line and the wait for a first reading. | — |

## Module Dependencies

- Depends on: None
- Used by: [`desktop/src`](../_ARCH.md) (`main.tsx`)
