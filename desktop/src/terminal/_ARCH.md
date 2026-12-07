# terminal — Managed Terminal

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

xterm.js integration layer holding one `ManagedTerminal` instance per session outside React's component tree, paired with geometry estimation, theme presets, and buffer search.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `geometry.ts` | Helper | Pre-layout grid estimation computing initial column/row bounds from pixel stage size and font size. | ✅ |
| `managed.test.ts` | Test | Unit tests for terminal registry, search matches, scrolling, and theme/size lifecycle. | — |
| `managed.ts` | Core | `ManagedTerminal` registry keeping xterm instances alive off-DOM so pre-mount output and background scrollback are preserved alongside search, zoom, theme, and scroll controls. | ✅ |
| `search.ts` | Helper | Case-insensitive active xterm buffer search accurately handling mixed ASCII and wide CJK cell widths. | ✅ |
| `theme.ts` | Helper | Terminal font stacks, line heights, font-size bounds, and synchronized dark/light color themes. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/platform`](../platform/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `@xterm/addon-fit`, `@xterm/addon-web-links`, `@xterm/xterm`
