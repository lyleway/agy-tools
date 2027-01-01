# terminal — Managed Terminal

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

xterm.js integration layer holding one `ManagedTerminal` instance per session outside React's component tree, paired with geometry estimation, theme presets, buffer search, GPU rendering for the terminal on screen, media/file paste helpers, OSC 52 clipboard translation, and OSC 9 notification forwarding.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `clipboard.test.ts` | Test | Unit tests for clipboard helpers: file/media paste detection, platform path quoting, and base64 UTF-8 encoding/decoding for OSC 52. | — |
| `clipboard.ts` | Helper | Terminal clipboard helpers: `hasFilePaste` detects file/image clipboard items, `formatPastedPaths` quotes dropped/copied paths for macOS shells and Windows terminals, `MEDIA_PASTE_KEY` (`Ctrl+V`) asks agy to attach clipboard media itself, and `encodeBase64Utf8` / `decodeBase64Utf8` serve OSC 52. | ✅ |
| `geometry.ts` | Helper | Pre-layout grid estimation computing initial column/row bounds from pixel stage size and font size. | ✅ |
| `gpu.test.ts` | Test | Unit tests for the GPU renderer switch: starting once, unsupported or failing WebGL, stopping and restarting, context-loss fallback, and stale loss events. | — |
| `gpu.ts` | Core | `GpuRenderer`: hands one terminal to xterm's WebGL renderer while it is on screen, releases it when hidden or stopped, and leaves the DOM renderer drawing when WebGL is unavailable or the context is lost. | ✅ |
| `managed-gpu.test.ts` | Test | Unit tests for when a managed terminal asks for the GPU: visibility, attach order, the GPU switch, refitting on renderer changes, unavailable GPU, disposal, and the global switch. | — |
| `managed.test.ts` | Test | Unit tests for terminal registry, search matches, scrolling, theme/size lifecycle, media paste (`Ctrl+V`), Ctrl+V/voice function key forwarding, OSC 52 clipboard copy and query, OSC 9 notifications, and the DOM fallback without WebGL. | — |
| `managed.ts` | Core | `ManagedTerminal` registry keeping xterm instances alive off-DOM so pre-mount output and background scrollback are preserved alongside search, zoom, theme, scroll controls, media paste (`pasteMedia`), OSC 52 clipboard copy/query and OSC 9 notification callbacks through `TerminalIo`, and GPU drawing for the one terminal on screen while hidden terminals use the DOM renderer. | ✅ |
| `search.ts` | Helper | Case-insensitive active xterm buffer search accurately handling mixed ASCII and wide CJK cell widths. | ✅ |
| `theme.ts` | Helper | Terminal font stacks, line heights, font-size bounds, and synchronized dark/light color themes. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/platform`](../platform/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `@xterm/addon-fit`, `@xterm/addon-web-links`, `@xterm/addon-webgl`, `@xterm/xterm`
