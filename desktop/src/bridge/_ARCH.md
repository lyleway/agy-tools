# bridge — Backend Bridge

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Single backend gateway for the frontend: TypeScript contract (`types`), real Tauri implementation (`tauri`), and browser ACP simulation (`mock`, `mock-data`).
`index.ts` selects one active bridge: Tauri in the desktop app, or the mock bridge in a standalone browser.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `index.ts` | Core | Bridge selector returning the real Tauri bridge inside Tauri windows and the simulated bridge in browsers. | ✅ |
| `mock-data.ts` | Helper | Sample snapshot, account, quota, and model catalog fixtures matching the Python core schema for mock previews and tests. | ✅ |
| `mock.ts` | Helper | Simulated backend supporting account quotas, refresh events, onboarding, default proxy simulation, update simulation, and rich interactive ACP sessions (`/perm`, `/ask`, `/exhaust`, `/fail`, `/exit`, `@` file search, diffs, replay). | ✅ |
| `tauri.ts` | Core | Tauri bridge mapping typed commands, ACP Channel events, OS drag-drop events, and image previews cleanly while normalizing failures into readable user messages. | ✅ |
| `types.ts` | Core | Complete `Bridge` contract covering commands, ACP session creation/command dispatch, drag-drop events, notifications, and subscriptions implemented by both Tauri and mock bridges. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/domain`](../domain/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `@tauri-apps/api`, `@tauri-apps/plugin-dialog`, `@tauri-apps/plugin-opener`
