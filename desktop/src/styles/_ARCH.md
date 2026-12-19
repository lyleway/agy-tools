# styles — Global Stylesheets

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Ordered global CSS stylesheets imported in sequence by `main.tsx`: design tokens and base rules first, shared UI primitives second, and feature-specific layouts last.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `account-rows.css` | Helper | The rows of the sidebar's account summary: name, rotation group, notes, and the quota windows with their bars. | — |
| `accounts.css` | Helper | Account cards, badge pills, the rotation group picker, the Antigravity app's auto-switch bar, and Account Management dialog styles. | — |
| `base.css` | Helper | Global base typography, reset rules, and top-level flex layout. | — |
| `dialog.css` | Helper | Shared modal dialog container, backdrop, header/footer, and form field styles. Also the footer button that sits at the start. | — |
| `dialogs.css` | Helper | Dialog-specific styling for boot splash, New Session picker, Account Choice cards, and default proxy controls. | — |
| `release-notes.css` | Helper | Release notes dialog text: headings, lists, bold text, and inline code. | — |
| `sidebar.css` | Helper | Left sidebar, the session list, the account summary panel's frame, and the footer with the about and terminal settings entries. | — |
| `stage.css` | Helper | Main workspace stage, empty guide, banners, and terminal container styles. | — |
| `terminal.css` | Helper | Terminal settings sections and switch rows, and the move from agy-bar: account list, bullet lists, and the accounts-only choice. | — |
| `tokens.css` | Helper | CSS custom properties defining dark base palette and system-aware light-mode overrides. | — |
| `tray.css` | Helper | Compact menu bar tray popover window layout, cards, badges, and action pills. | — |
| `ui.css` | Helper | Reusable UI primitive styles for buttons, spinners, quota bars, and avatars. Also the one-word status pill. | — |

## Module Dependencies

- Depends on: None
- Used by: [`desktop/src`](../_ARCH.md) (`main.tsx`)
