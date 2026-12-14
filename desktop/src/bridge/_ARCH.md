# bridge — Backend Bridge

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Single backend gateway for the frontend: TypeScript contract (`types`), real Tauri implementation (`tauri`), and browser simulation (`mock`, `mock-types`, `mock-data`).
`index.ts` selects one active bridge: Tauri in the desktop app, or the mock bridge in a standalone browser.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `index.ts` | Core | Bridge selector returning the real Tauri bridge inside Tauri windows and the simulated bridge in browsers. | ✅ |
| `mock-data.ts` | Helper | Sample snapshot, account, quota, model catalog, and recent-conversation fixtures matching the Python core schema for mock previews and tests. | ✅ |
| `mock-types.ts` | Helper | Options and control interface of the simulated bridge, including the simulated Antigravity app (closed, taking an account in place, or only reopening with consent), shared by the mock itself and the tests. | ✅ |
| `mock.ts` | Helper | Simulated backend supporting account quotas, rotation groups (a group name is normalized as the core does), the account the Antigravity app uses (it takes another account in place, or, in the simulated fallback, needs the user's agreement to be quit) with the group it switches within by itself (shown only while the group has an account) and the task that does it, refresh events, account onboarding, default proxy simulation, update simulation, a configurable official agy CLI version report, and scripted interactive sessions (`/exhaust`, `/fail`, `/exit`). | ✅ |
| `tauri.test.ts` | Test | The `switch_app` command mapping: the user's agreement is passed on exactly as given (never assumed), the outcome comes back as the status, and a refusal keeps the backend's own sentence; the `set_rotation_group` mapping: the name goes out as typed, the group the core stored (or none) comes back, and a refusal keeps the core's own sentence; the `set_app_auto_group` mapping the same way, and `start_app_auto` / `stop_app_auto` sent without arguments; the `agy_version` mapping: no arguments out, the core's report back as spelled, and a backend failure keeping its sentence. | — |
| `tauri.ts` | Core | Tauri bridge mapping interface methods to Tauri commands/events and normalizing failures into readable user messages. | ✅ |
| `types.ts` | Core | Complete `Bridge` contract covering commands (including putting an account in a rotation group, switching the Antigravity app's account, choosing the group it switches within by itself and starting or stopping the task that does it, and reporting the official agy CLI version against the newest one), default proxy control, streaming events, and subscriptions implemented by both Tauri and mock bridges. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/domain`](../domain/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/domain`](../domain/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `@tauri-apps/api`, `@tauri-apps/plugin-dialog`, `@tauri-apps/plugin-opener`
