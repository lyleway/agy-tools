# bridge — Backend Bridge

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Single backend gateway for the frontend: TypeScript contract (`types`), real Tauri implementation (`tauri`), and browser simulation (`mock`, `mock-types`, `mock-data`, `mock-setup`, `mock-listeners`).
`index.ts` selects one active bridge: Tauri in the desktop app, or the mock bridge in a standalone browser.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `index.ts` | Core | Bridge selector returning the real Tauri bridge inside Tauri windows and the simulated bridge in browsers. | ✅ |
| `mock-data.ts` | Helper | Sample snapshot, account, quota, model catalog, and recent-conversation fixtures matching the Python core schema for mock previews and tests. | ✅ |
| `mock-listeners.ts` | Helper | Set of callbacks one kind of simulated event is announced to; the simulated bridge keeps one for each (menu, refresh, session status, and so on). | ✅ |
| `mock-proxy.test.ts` | Test | The simulated network proxy: off to begin with, automatic finding what is running (and saying so when nothing is), a manual address kept when the way changes, the terminal environment going first, the hosts that skip it checked as the core does, and the refusals with the core's sentences. | — |
| `mock-proxy.ts` | Helper | Network proxy side of the simulated bridge: the setting and its answer behave the way the core's do (what a process would use, where from, whether it answers), and a control reads the setting back for the tests. | ✅ |
| `mock-setup.test.ts` | Test | The simulated terminal side: commands set up together with the `agy` function and taken away again (the user's own `agy` and a command something else occupies left alone, nothing where the system has no such thing), the display switches, and the move from agy-bar (nothing where agy-bar never was, a preview that changes nothing, a move that takes agy-bar out and sets the terminal up and is undone as it was, only the accounts moving, a refusal with its reason, nothing to undo before a move). | — |
| `mock-setup.ts` | Helper | Terminal side of the simulated bridge: the terminal commands, the HUD and title switches, and the move from agy-bar, which changes the simulated machine the way the core does and can be undone; with the sample data for them (`bareTerminal`, `noAgyBar`, `sampleMigration`). | ✅ |
| `mock-types.ts` | Helper | Options and control interface of the simulated bridge, including the simulated Antigravity app (closed, taking an account in place, or only reopening with consent), shared by the mock itself and the tests. Also the simulated terminal, display switches and what agy-bar left, and the controls to read them back. | ✅ |
| `mock.ts` | Helper | Simulated backend supporting account quotas, rotation groups (a group name is normalized as the core does), the account the Antigravity app uses (it takes another account in place, or, in the simulated fallback, needs the user's agreement to be quit) with the group it switches within by itself (shown only while the group has an account) and the task that does it, refresh events, account onboarding, update simulation, a configurable official agy CLI version report, and scripted interactive sessions (`/exhaust`, `/fail`, `/exit`). The terminal commands and the move from agy-bar are delegated to `mock-setup`, the network proxy to `mock-proxy`. | ✅ |
| `tauri.test.ts` | Test | The `switch_app` command mapping: the user's agreement is passed on exactly as given (never assumed), the outcome comes back as the status, and a refusal keeps the backend's own sentence; the `set_rotation_group` mapping: the name goes out as typed, the group the core stored (or none) comes back, and a refusal keeps the core's own sentence; the `set_app_auto_group` mapping the same way, and `start_app_auto` / `stop_app_auto` sent without arguments; the `agy_version` mapping: no arguments out, the core's report back as spelled, and a backend failure keeping its sentence. The terminal commands (read, set up and taken away, each answering with what is set up now), the display switches, and the migration commands (preview and apply each saying whether only the accounts move, undo, and a failure keeping the core's sentence). The network proxy commands (read with no arguments, the way and address out, the hosts that skip it out, and the core's sentence kept when it refuses). | — |
| `tauri.ts` | Core | Tauri bridge mapping interface methods to Tauri commands/events and normalizing failures into readable user messages. | ✅ |
| `types.ts` | Core | Complete `Bridge` contract covering commands (including putting an account in a rotation group, switching the Antigravity app's account, choosing the group it switches within by itself and starting or stopping the task that does it, and reporting the official agy CLI version against the newest one), network proxy control (read, choose the way, replace the hosts that skip it), streaming events, and subscriptions implemented by both Tauri and mock bridges. Also the terminal commands, the HUD and title switches, and the move from agy-bar (preview, apply, undo), and the `terminal-settings` menu action. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/domain`](../domain/_ARCH.md)
- Used by: [`desktop/src`](../_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/domain`](../domain/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md), [`desktop/src/test`](../test/_ARCH.md)
- External libraries: `@tauri-apps/api`, `@tauri-apps/plugin-dialog`, `@tauri-apps/plugin-opener`
