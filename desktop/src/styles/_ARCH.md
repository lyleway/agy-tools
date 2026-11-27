# styles — Global Stylesheets

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Ordered global CSS stylesheets imported in sequence by `main.tsx`: design tokens and base rules first, shared UI primitives second, and workspace, native chat/composer, dialog, and tray layouts last.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `accounts.css` | Helper | Account cards, badge pills, and Account Management dialog styles. | — |
| `base.css` | Helper | Global base typography, reset rules, and top-level flex layout. | — |
| `chat.css` | Helper | Native ACP chat workspace, timeline cards, AST Markdown formatting, collapsible thinking & tool blocks, line Diff views, and interactive permission/elicitation panels (with `user-select: text` enabled). | — |
| `composer.css` | Helper | Native multimodal composer textarea, attachment thumbnail strip, `/` & `@` autocomplete popup, live selector footer, and token usage bar. | — |
| `dialog.css` | Helper | Shared modal dialog container, backdrop, header/footer, and form field styles. | — |
| `dialogs.css` | Helper | Dialog-specific styling for boot splash, New Session picker, Account Choice cards, and default proxy controls. | — |
| `sidebar.css` | Helper | Left sidebar, session list rows, and bottom account summary panel styles. | — |
| `stage.css` | Helper | Main workspace stage, session header/banner, empty guide, and native drag-and-drop overlay styles. | — |
| `tokens.css` | Helper | CSS custom properties defining dark base palette, `[data-appearance='dark'|'light']` + system-aware themes, and `--chat-font-size`. | — |
| `tray.css` | Helper | Compact menu bar tray popover window layout, cards, badges, and action pills. | — |
| `ui.css` | Helper | Reusable UI primitive styles for buttons, spinners, switches, quota bars, and avatars. | — |

## Module Dependencies

- Depends on: None
- Used by: [`desktop/src`](../_ARCH.md) (`main.tsx`)
