# desktop — Desktop Application

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

Tauri v2 desktop application: the React frontend (`src`) interacts via Tauri commands and events with the Rust shell (`src-tauri`), which drives the Python core.
This directory holds the frontend build, TypeScript, ESLint, and asset configuration.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `.gitignore` | Config | Ignored frontend build artifacts and Tauri outputs. | — |
| `app-icon.png` | Asset | Master application icon source image. | — |
| `eslint.config.js` | Config | ESLint ruleset with strict type-checked TypeScript and React Hooks linting. | — |
| `index.html` | Core | HTML shell providing `#root` and loading `src/main.tsx`. | — |
| `package.json` | Config | Frontend dependencies and `dev`, `build`, `typecheck`, `lint`, and `test` scripts. | — |
| `pnpm-lock.yaml` | Config | Frontend dependency lockfile. | — |
| `tsconfig.json` | Config | Strict TypeScript compiler configuration. | — |
| `vite.config.ts` | Config | Vite bundler and Vitest configuration (fixed dev port, jsdom environment, setup script). | — |
| `src/` | Submodule | `desktop/src` — Frontend: domain rules (`domain`), state (`state`), UI (`components`), backend bridge (`bridge`), and terminal (`terminal`). | [_ARCH.md](src/_ARCH.md) |
| `src-tauri/` | Submodule | `desktop/src-tauri` — Rust shell: windowing, menus, capabilities, and PTY sessions running `agy-core launch`. | [_ARCH.md](src-tauri/_ARCH.md) |

## Module Dependencies

- Notes: This directory holds configuration only; the frontend (`src`) calls into the Rust shell (`src-tauri`) over Tauri commands and events, and the shell invokes `agylib` via `agy-core`.
