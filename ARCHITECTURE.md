# agy Manager — System Architecture

## Architecture Overview

`agy Manager` (`agy-tools`) lets a single user operate multiple Google accounts with the Antigravity CLI (`agy`): when the active account runs out of quota, it automatically switches accounts and resumes the conversation, while also allowing sessions to be pinned to a specific account or model. It consists of three layers:

- **Desktop App** (`desktop`): A React frontend communicates with a Rust shell via Tauri commands and events; the shell launches the Python core inside a PTY (ConPTY on Windows, `openpty` on macOS), so the terminal in each window is literally `agy` itself.
- **Python Core** (`agylib`, entrypoints in `bin`, native hook binary in `native/agy-hook`): Account & quota management, per-account model catalogs, session supervision and account switching (`supervisor`, also behind `agy-auto`), and hooks — using only the Python standard library and isolated OS backends in `agylib/_platform`.
- **Official `agy` CLI, Isolated File Slot & Keychain Backups**: `agy` CLI sessions are steered via `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and `cache/antigravity-keyring-unavailable` to read and refresh their active login in `~/.gemini/antigravity-cli/antigravity-oauth-token` (`0600` UTF-8 JSON), physically isolated from the Antigravity app's OS Keychain login (`gemini` / `antigravity`), which only `AppLoginSync` may write, and only to follow an automatic switch inside the rotation list. Per-account encrypted backups reside in OS Keychain / Credential Manager service `gemini-agy-backup`, and any in-place CLI token refresh is harvested back into `gemini-agy-backup` before switches, clears, or refreshes.

The exact same Python core also backs the standalone terminal CLI commands: `agy-auto` (PTY session supervisor), `agyq` (quota matrix overview), `agy-who`, and `agy-use` (inspect and switch the active login).

```mermaid
flowchart TB
    subgraph desktop["desktop Desktop App"]
        front["src Frontend<br/>React + zustand + xterm"]
        shell["src-tauri Shell<br/>Windows / Menu / Terminal Sessions"]
        front <-->|"Tauri commands & events"| shell
    end
    shell -->|"agy-core commands<br/>JSON / JSONL events / PTY"| core["agylib Python Core"]
    term["Terminal CLI: agy-auto / agyq / agy-who / agy-use"] --> core
    core --> slot["Isolated CLI file token slot<br/>& Keychain/WinCred backups"]
    core --> agy["agy process"]
    agy -->|"Stop / PreInvocation hooks"| hook["bin / native hook"]
    hook --> core
    core --> state["~/.cache/agy-tools<br/>Quota cache / Model catalog / Journal / Logs"]
```

## Module Navigation

| Module | Responsibility | Doc |
| --- | --- | --- |
| `agylib` | Python core | [_ARCH.md](agylib/_ARCH.md); designs: [MODEL_CATALOG_SYSTEM.md](agylib/MODEL_CATALOG_SYSTEM.md), [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md) |
| `bin` | CLI entrypoints and hook scripts | [_ARCH.md](bin/_ARCH.md) |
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
- **Quota Refresh**: `bridge.startRefresh(force, email?)` → Rust `stream` applies `AppProxy` env and runs `agy-core refresh [--email]`, forwarding JSONL progress lines as events → Frontend `accounts.handleRefresh` (progress events reload the account snapshot through `agy-core accounts`, one read at a time: requests that arrive during a read share one more read afterwards). The core harvests any newer CLI token and then concurrently (`ThreadPoolExecutor`, up to 4 workers) probes Google OAuth2 + Cloud Code `v1internal` (`loadCodeAssist`, `retrieveUserQuotaSummary`, `fetchUserInfo`, and `fetchAvailableModels`) directly via a Keep-Alive HTTPS connection pool (falling back to OS `curl` only for SOCKS/HTTPS proxies) using cached OAuth client credentials and each account's `gemini-agy-backup` `refresh_token`—zero `agy` spawns and zero `slot.lock` contention—while persisting refreshed access tokens back to `gemini-agy-backup` and flushing cache/catalog results per account.
- **Sessions**: `bridge.createSession` → Rust `sessions` injects optional per-session proxy env (`proxy::env_with_proxy` setting upper/lowercase HTTP/HTTPS/ALL proxy vars plus loopback exclusions) and spawns `agy-core launch` inside a PTY → the core chooses the starting account, confirms login, and runs `agy` under supervision with `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1`; raw terminal bytes stream over a Tauri channel straight to xterm, while session status changes are written atomically to a state file watched by the shell. Switching a session to another account reopens the same conversation (`--resume`) in a fresh terminal.
- **Quota Exhaustion**: `agy`'s Stop hook appends payloads to a per-spawn `AGY_AUTO_EVENTS` file; the supervisor (`Supervisor`, for desktop sessions and `agy-auto`) picks the next eligible account (probing backups directly over HTTPS without slot swapping), swaps the isolated CLI file slot (`antigravity-oauth-token`), moves the Antigravity app's login along only if it is still on the exhausted rotation account (`AppLoginSync`), cleans stale event state, and restarts `agy` with the same `--conversation=<id>`. Details in [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md); account/model compatibility in [MODEL_CATALOG_SYSTEM.md](agylib/MODEL_CATALOG_SYSTEM.md).
- **Add Account**: `bridge.startAddAccount` → Rust `stream` applies `AppProxy` env and runs `agy-core add-account`, driving `agy --gemini_dir <ephemeral_temp_dir>` with `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and a keyring bypass marker (zero clearing or locking of the live CLI slot or IDE Keychain); auth URLs and outcomes arrive as events, and auth codes go back via `submitAuthCode`. Once an account is added (or signed in again) the window checks that account at once with `accounts.verifyAccount`: a forced single-account refresh that waits behind a refresh already running instead of being dropped, so the verdict cached for the previous login never outlives it.
- **Default Proxy & Updates**: `bridge.setDefaultProxy` validates and updates Rust `AppProxy` state (synced at boot from `state/prefs` `defaultProxy`), used across `start_refresh`, `start_add_account`, and `updater` (`check` / `prepare` via `/usr/bin/curl` on macOS or WinHTTP on Windows).

## Data & Files

| Location | Contents | Owner |
| --- | --- | --- |
| `~/.gemini/antigravity-cli/antigravity-oauth-token` (`0600`) & `cache/antigravity-keyring-unavailable` | Isolated CLI active login file and keyring-bypass marker | `agylib.token_slot`, `agylib.accounts` |
| Keychain / WinCred backups (`gemini-agy-backup`) | Per-account encrypted OAuth backups (never contains the app's login) | `agylib.accounts` |
| Keychain / WinCred `gemini/antigravity` | The Antigravity app's own login; read once for Day-1 migration, otherwise written only to follow an automatic switch between rotation accounts, never deleted | `agylib.app_login` |
| `~/Library/Application Support/sparkle/` (or `%APPDATA%\agy-tools\`) | Account roster, manual-only list, private gemini config dir for CLI probes | `agylib.roster`, `agylib.probe` |
| `~/.cache/agy-tools/` | Quota cache, model catalog, slot lock, Day-1 CLI migration marker (`cli-slot-migrated`), temporary event files, launch logs, journal, hook verification record, unguarded reminder marker | `agylib` |
| `~/.gemini/config/hooks.json` | `agy` hook config (`agy-auto` entry) | `agylib.hooks` |
| WebView `localStorage` (prefix `agy.`) | Last launch selections, default & recent proxies, account colors, sidebar width, account collapse/compact flags, terminal appearance & font size, restorable session tabs | Frontend `state/prefs` |

## Core Dependencies

- Runtime: macOS 12+ (`security` Keychain CLI, Python 3.10+) or Windows 10/11 (WinCred API, bundled portable CPython 3.12 + `agy-hook.exe`), plus the official `agy` CLI.
- Python core: Python standard library only (`agylib/_platform` isolates POSIX & Win32 ctypes/APIs).
- Rust shell: Tauri 2 (dialog & opener plugins), `serde_json`, `portable-pty`, `sha2`, `libc` (macOS), `windows-sys` (Windows).
- Frontend: React 19, zustand, xterm.js, Vite, and Vitest.

## Architectural Constraints

- **The isolated CLI slot is mutated only under lock; refreshes and onboarding never touch it.** `AccountStore.write_slot` and `clear_slot` harvest fresher CLI tokens and raise if `slot.lock` is not held; session launches restore the file slot in `finally`, `add-account` runs in an ephemeral `--gemini_dir` with zero slot clearing/locking, direct HTTP quota refreshes read backups lock-free without touching `slot.lock` or `antigravity-oauth-token`, and the app's Keychain login (`gemini/antigravity`) is written only by `AppLoginSync` after an automatic switch (guarded: both accounts in the rotation list, the app still on the exhausted account, value unchanged since the check, read-back verified) and never deleted; pinned sessions, manual switches, launches, refreshes and onboarding never touch it.
- **When in doubt, don't supervise or block.** Hooks always reply `{}`; ambiguous errors warn without forcing a switch; accounts with unknown model catalogs are never marked unsupported.
- **Desktop app never touches raw account data directly.** The shell only delegates through `agy-core` CLI commands, and the frontend only accesses the backend through `bridge`.
- **Business rules live in `domain`.** `domain` depends on neither React, Zustand, nor the backend, making quota/catalog/session logic independently unit-testable and kept in parity with Python (`MODEL_CATALOG_SYSTEM.md`).
- **User-facing strings are written for humans.** `UserFacingError` separates human messages from technical log details, enforced by `test_user_copy.py`.
- **Automated tests never touch real `agy` or external Google endpoints.** `tests/__init__.py` points `probe.AGY_BIN` and `cloud_identity.AGY_BIN` to a nonexistent path and redirects `cloud_probe` URLs to loopback; real-binary checks live in manually run `e2e_*.py` scripts.
- **Code quality enforced by tooling.** `ruff` (including `RUF`, `UP`, `B`) & `mypy` (`strict`, `disallow_any_explicit`); ESLint (`strictTypeChecked`, no `any`) & strict `tsc`; Clippy `all`. Keep files concise (target ≤ 400 lines).
