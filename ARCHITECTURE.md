# agy Manager — System Architecture

## Architecture Overview

`agy Manager` (`agy-tools`) lets a single user operate multiple Google accounts with the Antigravity CLI (`agy`): when the active account runs out of quota, it automatically switches accounts and resumes the conversation, while also allowing sessions to be pinned to a specific account or model. It consists of three layers:

- **Desktop App** (`desktop`): A React frontend communicates with a Rust shell via Tauri commands and events; the shell launches the Python core inside a PTY (ConPTY on Windows, `openpty` on macOS), so the terminal in each window is literally `agy` itself.
- **Python Core** (`agylib`, entrypoints in `bin`, native hook binary in `native/agy-hook`): Account & quota management, per-account model catalogs, session supervision and account switching, and hooks — using only the Python standard library and isolated OS backends in `agylib/_platform`.
- **Official `agy` CLI & OS Credential Slot**: `agy` reads its active login from a single credential slot (`gemini` / `antigravity` in macOS Keychain, or `gemini:antigravity` raw JSON in Windows Credential Manager); switching accounts simply swaps another account's saved backup into that slot.

The exact same core also backs the standalone CLI commands: `agy-auto` (session supervisor), `agyq` (quota matrix overview), `agy-who`, and `agy-use` (inspect and switch the active login).

```mermaid
flowchart TB
    subgraph desktop["desktop Desktop App"]
        front["src Frontend<br/>React + zustand + xterm"]
        shell["src-tauri Shell<br/>Windows / Menu / Terminal Sessions"]
        front <-->|"Tauri commands & events"| shell
    end
    shell -->|"agy-core commands<br/>JSON / JSONL events / PTY"| core["agylib Python Core"]
    term["Terminal CLI: agy-auto / agyq / agy-who / agy-use"] --> core
    core --> slot["macOS Keychain slot & account backups"]
    core --> agy["agy process"]
    agy -->|"Stop / PreInvocation hooks"| hook["bin hook scripts"]
    hook --> core
    core --> state["~/.cache/agy-tools<br/>Quota cache / Model catalog / Session status / Logs"]
```

## Module Navigation

| Module | Responsibility | Doc |
| --- | --- | --- |
| `agylib` | Python core | [_ARCH.md](agylib/_ARCH.md); designs: [MODEL_CATALOG_SYSTEM.md](agylib/MODEL_CATALOG_SYSTEM.md), [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md) |
| `bin` | CLI entrypoints and two `agy` hook scripts | [_ARCH.md](bin/_ARCH.md) |
| `tests` | Python tests, fixtures, and golden files | [_ARCH.md](tests/_ARCH.md) |
| `desktop` | Desktop app build & lint configuration | [_ARCH.md](desktop/_ARCH.md) |
| `desktop/src` | Frontend | [_ARCH.md](desktop/src/_ARCH.md) |
| `desktop/src/domain` | Pure domain rules (quotas, model catalogs, sessions, proxies, formatting) | [_ARCH.md](desktop/src/domain/_ARCH.md) |
| `desktop/src/state` | Zustand stores, user commands, backend wiring, local preferences | [_ARCH.md](desktop/src/state/_ARCH.md) |
| `desktop/src/bridge` | Frontend-to-backend bridge interface, Tauri & mock implementations | [_ARCH.md](desktop/src/bridge/_ARCH.md) |
| `desktop/src/components` | UI components (`dialogs` modals, `ui` shared primitives) | [_ARCH.md](desktop/src/components/_ARCH.md) |
| `desktop/src/terminal` | Managed xterm terminal layer | [_ARCH.md](desktop/src/terminal/_ARCH.md) |
| `desktop-tauri` (`desktop/src-tauri`) | Rust shell | [_ARCH.md](desktop/src-tauri/_ARCH.md) |

## Key Data Flows

- **Account Inventory**: Window → `bridge.accounts` → Rust `commands::accounts` → `agy-core accounts` → `inventory.snapshot` (email, rotation membership, subscription tier, region code, default model, quota, available models, plus Google `verify_url` when `ineligible`) → Frontend `Account`.
- **Quota Refresh**: `bridge.startRefresh(force, email?)` → Rust `stream` applies `AppProxy` env and runs `agy-core refresh [--email]`, forwarding JSONL progress lines as events → Frontend `accounts.handleRefresh`. The core supports full or single-account probing (passing `retain_accounts` to preserve cached quotas/models for other accounts) while passively collecting tier, region code, and model tags via `cloud_relay` (loopback excluded via `NO_PROXY`); results are flushed per account and single-account refresh spinners stay scoped to the target card.
- **Sessions**: `bridge.createSession` → Rust `sessions` injects optional per-session proxy env (`proxy::env_with_proxy` setting upper/lowercase HTTP/HTTPS/ALL proxy vars plus loopback exclusions) and spawns `agy-core launch` inside a PTY → the core chooses the starting account, confirms login, and runs `agy` under supervision; raw terminal bytes stream over a Tauri channel straight to xterm, while session status changes are written atomically to a state file watched by the shell.
- **Quota Exhaustion**: `agy`'s Stop hook forwards event payloads to the supervisor; the supervisor selects the next eligible account, swaps the Keychain slot, and restarts `agy` with the same `--conversation=<id>`. Details in [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md); account/model compatibility in [MODEL_CATALOG_SYSTEM.md](agylib/MODEL_CATALOG_SYSTEM.md).
- **Add Account**: `bridge.startAddAccount` → Rust `stream` applies `AppProxy` env and runs `agy-core add-account`, driving `agy`'s built-in Google OAuth login; auth URLs and outcomes arrive as events, and auth codes go back via `submitAuthCode`.
- **Default Proxy & Updates**: `bridge.setDefaultProxy` validates and updates Rust `AppProxy` state (synced at boot from `state/prefs` `defaultProxy`), used across `start_refresh`, `start_add_account`, and `updater` (`check` / `prepare` via `/usr/bin/curl`).

## Data & Files

| Location | Contents | Owner |
| --- | --- | --- |
| Keychain slot (service `gemini`, account `antigravity`) & backups (service `gemini-agy-backup`) | Current active login and per-account encrypted backups | `agylib.accounts` |
| `~/Library/Application Support/sparkle/` | Account roster, manual-only list, private gemini config dir for probes | `agylib.roster`, `agylib.probe` |
| `~/.cache/agy-tools/` | Quota cache, model catalog, slot lock, slot owner record, event files, launch logs, journal, hook verification record, unguarded reminder marker, probe stubs | `agylib` |
| `~/.cache/agy-tools/app/` | Per-session status JSON files | `agylib.session_status`, Rust shell `status` |
| `~/.gemini/config/hooks.json` | `agy` hook config (`agy-auto` entry) | `agylib.hooks` |
| WebView `localStorage` (prefix `agy.`) | Last launch selections, default & recent proxies, account colors, sidebar width, account collapse/compact flags, terminal theme & font size | Frontend `state/prefs` |

## Core Dependencies

- Runtime: macOS 12+ (`security` Keychain CLI, Python 3.10+) or Windows 10/11 (WinCred API, bundled portable CPython 3.12 + `agy-hook.exe`), plus the official `agy` CLI.
- Python core: Python standard library only (`agylib/_platform` isolates POSIX & Win32 ctypes/APIs).
- Rust shell: Tauri 2 (dialog & opener plugins), `portable-pty`, `serde_json`, `sha2`, `libc` (macOS), `windows-sys` (Windows).
- Frontend: React 19, zustand, xterm.js, Vite, and Vitest.

## Architectural Constraints

- **The slot is only mutated under lock and is always restored.** `AccountStore.write_slot` raises if the lock is not held; probes, session starts, and switches restore the slot in `finally` (except intentional retention after a successful handoff), and interrupted logins restore via `recover_slot`. Background refreshes yield whenever an interactive caller waits.
- **When in doubt, don't supervise or block.** Hooks always reply `{}`; ambiguous errors warn without forcing a switch; accounts with unknown model catalogs are never marked unsupported.
- **Desktop app never touches raw account data directly.** The shell only delegates through `agy-core` CLI commands (managing only session status files), and the frontend only accesses the backend through `bridge`.
- **Business rules live in `domain`.** `domain` depends on neither React, Zustand, nor the backend, making quota/catalog/session logic independently unit-testable and kept in parity with Python (`MODEL_CATALOG_SYSTEM.md`).
- **User-facing strings are written for humans.** `UserFacingError` separates human messages from technical log details, enforced by `test_user_copy.py`.
- **Automated tests never touch real `agy`.** `tests/__init__.py` points `probe.AGY_BIN` to a nonexistent path; real-binary checks live in manually run `e2e_*.py` scripts.
- **Code quality enforced by tooling.** `ruff` (including `RUF`, `UP`, `B`) & `mypy` (`strict`, `disallow_any_explicit`); ESLint (`strictTypeChecked`, no `any`) & strict `tsc`; Clippy `all`. Keep files concise (target ≤ 400 lines).
