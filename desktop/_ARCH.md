# desktop — Desktop Application

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

Tauri v2 desktop application: the React frontend (`src`) interacts via Tauri commands, Channels, and events with the Rust shell (`src-tauri`), which spawns `agy-core acp-session` and short JSON / JSONL commands.
This directory holds the frontend build, TypeScript, ESLint, and asset configuration.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `.gitignore` | Config | Ignored frontend build artifacts and Tauri outputs. | — |
| `app-icon.png` | Asset | Master application icon source image. | — |
| `eslint.config.js` | Config | ESLint ruleset with strict type-checked TypeScript and React Hooks linting. | — |
| `index.html` | Core | HTML shell providing `#root` and loading `src/main.tsx`. | — |
| `package.json` | Config | Frontend dependencies (`marked`, React, Zustand) and `dev`, `build`, `typecheck`, `lint`, `test` scripts. | — |
| `pnpm-lock.yaml` | Config | Frontend dependency lockfile. | — |
| `tsconfig.json` | Config | Strict TypeScript compiler configuration. | — |
| `vite.config.ts` | Config | Vite bundler and Vitest configuration (fixed dev port, jsdom environment, setup script). | — |
| `src/` | Submodule | `desktop/src` — Frontend: domain rules & ACP reducers (`domain`), stores (`state`), native UI (`components`), backend bridge (`bridge`), and styles (`styles`). | [_ARCH.md](src/_ARCH.md) |
| `src-tauri/` | Submodule | `desktop/src-tauri` — Rust shell: windowing, menus, drag-drop events, and supervised `agy-core acp-session` IPC bridging. | [_ARCH.md](src-tauri/_ARCH.md) |

## Module Dependencies

- Notes: This directory holds configuration only; the frontend (`src`) calls into the Rust shell (`src-tauri`) over Tauri commands, Channels, and events, and the shell invokes `agylib` via `agy-core`.
