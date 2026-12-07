# styles — Global Stylesheets

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Ordered global CSS stylesheets imported in sequence by `main.tsx`: design tokens and base rules first, shared UI primitives second, and feature-specific layouts last.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `accounts.css` | Helper | Account cards, badge pills, the rotation group picker, the Antigravity app's auto-switch bar, and Account Management dialog styles. | — |
| `base.css` | Helper | Global base typography, reset rules, and top-level flex layout. | — |
| `dialog.css` | Helper | Shared modal dialog container, backdrop, header/footer, and form field styles. | — |
| `dialogs.css` | Helper | Dialog-specific styling for boot splash, New Session picker, Account Choice cards, and default proxy controls. | — |
| `release-notes.css` | Helper | Release notes dialog text: headings, lists, bold text, and inline code. | — |
| `sidebar.css` | Helper | Left sidebar, session list rows, and bottom account summary panel styles. | — |
| `stage.css` | Helper | Main workspace stage, empty guide, banners, and terminal container styles. | — |
| `tokens.css` | Helper | CSS custom properties defining dark base palette and system-aware light-mode overrides. | — |
| `tray.css` | Helper | Compact menu bar tray popover window layout, cards, badges, and action pills. | — |
| `ui.css` | Helper | Reusable UI primitive styles for buttons, spinners, quota bars, and avatars. | — |

## Module Dependencies

- Depends on: None
- Used by: [`desktop/src`](../_ARCH.md) (`main.tsx`)
