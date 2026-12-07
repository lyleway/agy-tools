# agy Manager — System Architecture

## Architecture Overview

`agy Manager` (`agy-tools`) lets a single user operate multiple Google accounts with the Antigravity CLI (`agy`): when the active account runs out of quota, it automatically switches to another account of the same user-named rotation group and resumes the conversation, while also allowing sessions to be pinned to a specific account or model. It consists of three layers:

- **Desktop App** (`desktop`): A React frontend communicates with a Rust shell via Tauri commands and events; the shell launches the Python core inside a PTY (ConPTY on Windows, `openpty` on macOS), so the terminal in each window is literally `agy` itself.
- **Python Core** (`agylib`, entrypoints in `bin`, native hook binary in `native/agy-hook`): Account & quota management, per-account model catalogs, session supervision and account switching (`supervisor`, also behind `agy-auto`), and hooks — using only the Python standard library and isolated OS backends in `agylib/_platform`. The core makes no network request to Google itself: quota and model lists are asked of the official `agy` process.
- **Official `agy` CLI, Isolated File Slot & Keychain Backups**: `agy` CLI sessions are steered via `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and `cache/antigravity-keyring-unavailable` to read and refresh their active login in `~/.gemini/antigravity-cli/antigravity-oauth-token` (`0600` UTF-8 JSON), physically isolated from the Antigravity app's OS Keychain login (`gemini` / `antigravity`), which only `AppLogin` may write, and only when the user asks to switch the app (`AppSwitch`: quit, switch, reopen). Per-account encrypted backups reside in OS Keychain / Credential Manager service `gemini-agy-backup`, and any in-place CLI token refresh is harvested back into `gemini-agy-backup` before switches, clears, or refreshes.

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
    core -->|"only when the user asks (macOS):<br/>quit, switch login, reopen"| app["Antigravity app"]
    agy -->|"Stop / PreInvocation hooks"| hook["bin / native hook"]
    hook --> core
    core --> state["~/.cache/agy-tools<br/>Quota cache / Model catalog / Journal / Logs"]
```

## Module Navigation

| Module | Responsibility | Doc |
| --- | --- | --- |
| `.` (repository root) | Installers, CI workflows, project configuration, and top-level docs | [_ARCH.md](_ARCH.md) |
| `agylib` | Python core | [_ARCH.md](agylib/_ARCH.md); designs: [MODEL_CATALOG_SYSTEM.md](agylib/MODEL_CATALOG_SYSTEM.md), [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md) |
| `agylib/_platform` | macOS and Windows backends: credential storage, file locks, pseudo-terminals, process trees, signals, paths | [_ARCH.md](agylib/_platform/_ARCH.md) |
| `bin` | CLI entrypoints and hook scripts | [_ARCH.md](bin/_ARCH.md) |
| `native/agy-hook` | Native hook program for Windows: the `Stop` and `PreInvocation` hooks and the browser-login stand-in | [_ARCH.md](native/agy-hook/src/_ARCH.md) |
| `scripts` | Build and release helpers: portable Python staging, version consistency check | [_ARCH.md](scripts/_ARCH.md) |
| `tests` | Python tests, fixtures, and golden files | [_ARCH.md](tests/_ARCH.md) |
| `desktop` | Desktop app build & lint configuration | [_ARCH.md](desktop/_ARCH.md) |
| `desktop/src` | Frontend | [_ARCH.md](desktop/src/_ARCH.md) |
| `desktop/src/domain` | Pure domain rules (quotas, model catalogs, sessions, proxies, formatting) | [_ARCH.md](desktop/src/domain/_ARCH.md) |
| `desktop/src/state` | Zustand stores, user commands, backend wiring, local preferences | [_ARCH.md](desktop/src/state/_ARCH.md) |
| `desktop/src/bridge` | Frontend-to-backend bridge interface, Tauri & mock implementations | [_ARCH.md](desktop/src/bridge/_ARCH.md) |
| `desktop/src/components` | UI components (`dialogs` modals, `ui` shared primitives) | [_ARCH.md](desktop/src/components/_ARCH.md) |
| `desktop/src/components/dialogs` | Modal dialogs | [_ARCH.md](desktop/src/components/dialogs/_ARCH.md) |
| `desktop/src/components/ui` | Shared UI primitives | [_ARCH.md](desktop/src/components/ui/_ARCH.md) |
| `desktop/src/terminal` | Managed xterm terminal layer | [_ARCH.md](desktop/src/terminal/_ARCH.md) |
| `desktop/src/platform` | Platform adapters: shortcut modifiers, macOS trackpad tap fix | [_ARCH.md](desktop/src/platform/_ARCH.md) |
| `desktop/src/styles` | Global stylesheets | [_ARCH.md](desktop/src/styles/_ARCH.md) |
| `desktop/src/test` | Frontend test support | [_ARCH.md](desktop/src/test/_ARCH.md) |
| `desktop-tauri` (`desktop/src-tauri`) | Rust shell | [_ARCH.md](desktop/src-tauri/_ARCH.md) |
| `desktop/src-tauri/src` | Rust shell source | [_ARCH.md](desktop/src-tauri/src/_ARCH.md) |
| `desktop/src-tauri/tests` | Rust integration tests | [_ARCH.md](desktop/src-tauri/tests/_ARCH.md) |

## Key Data Flows

- **Account Inventory**: Window → `bridge.accounts` → Rust `commands::accounts` → `agy-core accounts` → `inventory.snapshot` (email, rotation group, subscription tier, quota, available models, plus Google `verify_url` when `ineligible`) → Frontend `Account`.
- **Quota Refresh**: `bridge.startRefresh(force, email?)` → Rust `stream` applies `AppProxy` env and runs `agy-core refresh [--email]`, forwarding JSONL progress lines as events → Frontend `accounts.handleRefresh` (progress events reload the account snapshot through `agy-core accounts`, one read at a time: requests that arrive during a read share one more read afterwards). For each due account the core runs the official `agy usage --json` (and `agy models` when the catalog is due) inside that account's persistent private probe home (`agy-probe/<hash>`, which holds a login copy that `agy` refreshes in place): at most two `agy` processes at once, one retry pass for failures, the output taken as soon as the JSON is complete, a browser sign-in prompt intercepted and treated as `auth_failed`, results flushed per account. The session slot and `slot.lock` are never involved.
- **Live Quota**: a supervised `agy` is started with `--settings` that routes its status line through a helper script (`~/.cache/agy-tools/bin/agy-auto-statusline`). The helper leaves each payload `agy` hands its status line (account, plan, quota) in `~/.cache/agy-tools/live/<supervisor pid>.json` and then runs the user's own status line command on the same input, so the display is unchanged. `LiveQuota` folds that payload into the quota cache while the session runs, so the account in use needs no probe. Not available on Windows, nor with an `agy` whose `--help` does not list `--settings` (asked once per session), where quota comes from probes only.
- **Sessions**: `bridge.createSession` → Rust `sessions` injects optional per-session proxy env (`proxy::env_with_proxy` setting upper/lowercase HTTP/HTTPS/ALL proxy vars plus loopback exclusions) and spawns `agy-core launch` inside a PTY → the core chooses the starting account (for an automatic session the window passes `auto:<group>` and the core takes that group's best account), confirms login, and runs `agy` under supervision with `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1`; raw terminal bytes stream over a Tauri channel straight to xterm, while session status changes are written atomically to a state file watched by the shell. Switching a session to another account reopens the same conversation (`--resume`) in a fresh terminal.
- **Quota Exhaustion**: `agy`'s Stop hook appends payloads to a per-spawn `AGY_AUTO_EVENTS` file; the supervisor (`Supervisor`, for desktop sessions and `agy-auto`) picks the next eligible account among the other accounts of the exhausted account's rotation group (never another group's; an account in no group is never switched away from or to), taking a fresh cached quota report, otherwise one `agy usage` probe of that candidate in its probe home, so a cached failure or refusal is asked again; if the probe fails too, its last good report stands in when it showed some quota, and a candidate that cannot be judged is reported as such, never as a shortage of quota; abandoned at once if the session is told to stop), swaps the isolated CLI file slot (`antigravity-oauth-token`), cleans stale event state, and restarts `agy` with the same `--conversation=<id>`, sending `继续` (`Settings.continue_prompt`) to pick up. The Antigravity app is never touched by this. Details in [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md); account/model compatibility in [MODEL_CATALOG_SYSTEM.md](agylib/MODEL_CATALOG_SYSTEM.md).
- **Rotation Groups**: the user puts each account in a named group (or none) from the account manager. `bridge.setRotationGroup(email, group)` → Rust `commands::set_rotation_group` → `agy-core group <email> --name=<group>` → `rotation_groups.assign`, which alone normalizes the name (whitespace, 24 characters at most, an existing group's spelling adopted ignoring case) and answers with the name as stored → Frontend `accounts.setRotationGroup` shows that name. Groups live in one small file (`agy-rotation-groups.json`, `{e-mail: group}`), read afresh at every switch, so a change applies to running sessions at their next switch. Details in [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md).
- **Antigravity App Switch** (macOS): from an account card the user asks that the Antigravity desktop app use that account. `bridge.switchApp(email, quitRunning)` → Rust `commands::switch_app` → `agy-core app-switch <email> [--quit-running]` → `AppSwitch.run`. The app's current login and the target's backup must both exist. A running app is left alone and the answer is `needs_quit` (the window then asks the user, and only after they agree asks again with `--quit-running`). With that agreement the app's main process is asked to quit and the whole bundle must be gone within 30 s (what the main process leaves behind is asked only once it has gone; nothing is ever forced); if any is left the run stops before writing anything. `AppLogin.hand_over` then writes the login (refused if the app's login changed since it was read, read back to confirm), and the app is opened again — also when the write failed, so a quit app always comes back. `inventory.snapshot` reports the account the app is signed in with as `app_email` (absent where the app cannot be switched, while it is signed out, or when its login is unreadable); the cards tag that account "Antigravity 使用中" and offer the switch on the others. Windows has no app process control (`antigravity_app()` is `None`), so nothing of this is offered there.
- **Agy Build Check**: every session start (`agy-core launch`, `agy-auto`) also starts a background thread that judges the installed `agy` build unless it has passed already. It runs `agy` twice against `fakecloud` in a throwaway sandbox (login copy, `agy`'s self-update off, deleted afterwards), keeps the verdict per build in `build-record.json`, says nothing when the build passes, and sends one desktop notification when it fails twice (a failed build is looked at again at later starts, without another notification). The session never waits for it, and ending the session cancels it. Details in [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md).
- **Agy Update Notice**: the same session start also begins a background look, repeated hourly, at the newest `agy` version (read with `curl` from the manifest `agy`'s own updater reads, so what is announced is what `agy` would install). A session keeps the `agy` it started with, so the user is told, once per version and across all sessions, only when there is something to do: a newer `agy` already installed (reopen the session) or one that is not and that `agy` will not install by itself (run `agy update`; that is the case on Windows, where the tools switch `agy`'s self-update off). While `agy` can still install it by itself the look waits. One desktop notification per version (`update-notice.json`, with its lock), nothing when the version cannot be read, and the session never waits for it. Details in [ACCOUNT_ROTATION_SYSTEM.md](agylib/ACCOUNT_ROTATION_SYSTEM.md).
- **Add Account**: `bridge.startAddAccount` → Rust `stream` applies `AppProxy` env and runs `agy-core add-account`, driving `agy --gemini_dir <ephemeral_temp_dir>` with `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and a keyring bypass marker (zero clearing or locking of the live CLI slot or IDE Keychain); auth URLs and outcomes arrive as events, and auth codes go back via `submitAuthCode`. Once an account is added (or signed in again) the window checks that account at once with `accounts.verifyAccount`: a forced single-account refresh that waits behind a refresh already running instead of being dropped, so the verdict cached for the previous login never outlives it.
- **Default Proxy & Updates**: `bridge.setDefaultProxy` validates and updates Rust `AppProxy` state (synced at boot from `state/prefs` `defaultProxy`), used across `start_refresh`, `start_add_account`, and `updater` (`check` / `prepare` via `/usr/bin/curl` on macOS or WinHTTP on Windows).

## Data & Files

| Location | Contents | Owner |
| --- | --- | --- |
| `~/.gemini/antigravity-cli/antigravity-oauth-token` (`0600`) & `cache/antigravity-keyring-unavailable` | Isolated CLI active login file and keyring-bypass marker | `agylib.token_slot`, `agylib.accounts` |
| Keychain / WinCred backups (`gemini-agy-backup`) | Per-account encrypted OAuth backups (never contains the app's login) | `agylib.accounts` |
| Keychain / WinCred `gemini/antigravity` | The Antigravity app's own login; read for Day-1 migration and to show which account the app uses, written only by an app switch the user asked for (never by automatic rotation), never created or deleted | `agylib.app_login` |
| `~/Library/Application Support/sparkle/` (or `%LOCALAPPDATA%\sparkle\`) | Account roster (`agy-accounts.txt`), rotation groups (`agy-rotation-groups.json`, with its lock), per-account private probe homes (`agy-probe/`) | `agylib.roster`, `agylib.rotation_groups`, `agylib.probe_home` |
| `~/.cache/agy-tools/` (or `%LOCALAPPDATA%\agy-tools\cache\`) | Quota cache, model catalog, slot lock, Day-1 CLI migration marker (`cli-slot-migrated`), temporary event files, live status payloads (`live/`), status-line helper (`bin/`), launch logs, journal, the record of the `agy` build the hook check judged last (`build-record.json`, with its lock), the newest `agy` version the user was told about (`update-notice.json`, with its lock), unguarded reminder marker | `agylib` |
| `~/.gemini/config/hooks.json` | `agy` hook config (`agy-auto` entry) | `agylib.hooks` |
| WebView `localStorage` (prefix `agy.`) | Last launch selections, default & recent proxies, account colors, sidebar width, account collapse/compact flags, terminal appearance & font size, restorable session tabs | Frontend `state/prefs` |

## Core Dependencies

- Runtime: macOS 12+ (`security` Keychain CLI, Python 3.10+) or Windows 10/11 (WinCred API, bundled portable CPython 3.12 + `agy-hook.exe`), plus the official `agy` CLI.
- Python core: Python standard library only (`agylib/_platform` isolates POSIX & Win32 ctypes/APIs).
- Rust shell: Tauri 2 (dialog & opener plugins), `serde_json`, `portable-pty`, `sha2`, `libc` (macOS), `windows-sys` (Windows).
- Frontend: React 19, zustand, xterm.js, Vite, and Vitest.

## Build from Source

Both installers need `pnpm`, `cargo` and `cargo-tauri`, and clone the repository first when run outside a checkout (macOS: `~/.local/share/agy-tools`, Windows: `%LOCALAPPDATA%\agy-tools\src`).

- **macOS**: `./install.sh --build` (or `curl -fsSL https://raw.githubusercontent.com/lyleway/agy-tools/main/install.sh | bash -s -- --build`) runs `pnpm install --frozen-lockfile && cargo tauri build --bundles app` in `desktop` and installs the bundle into `/Applications`.
- **Windows**: `.\install.ps1 -Build` builds `agy-hook.exe` and copies it to `%LOCALAPPDATA%\agy-tools\bin`, stages the portable CPython (`scripts/fetch-win-python.ps1`), builds the per-user NSIS setup (`cargo tauri build --bundles nsis`) and runs it silently.

## Architectural Constraints

- **The isolated CLI slot is mutated only under lock; refreshes and onboarding never touch it.** `AccountStore.write_slot` and `clear_slot` harvest fresher CLI tokens and raise if `slot.lock` is not held; session launches restore the file slot in `finally`, `add-account` runs in an ephemeral `--gemini_dir` with zero slot clearing/locking, quota refreshes run `agy` in per-account probe homes without touching `slot.lock` or `antigravity-oauth-token`, and the app's Keychain login (`gemini/antigravity`) is written only by `AppLogin.hand_over`, when the user asks to switch the app (guarded: the target has a backup, the app's login is unchanged since it was read, a running app was fully quit first with the user's agreement, the value reads back identical) and is never created or deleted; automatic rotation, sessions, launches, refreshes and onboarding never touch it (`test_app_login.py` pins which modules may reach it).
- **No account token is presented to Google by our code.** Quota and model lists come from the official `agy` process (`usage --json`, `models`, and its own status line); `agylib` holds no OAuth client, builds no Cloud Code request and spoofs no client identity. Credentials are only copied between storage locations that `agy` itself reads (the CLI file slot, probe homes, the hook check's throwaway sandbox).
- **When in doubt, don't supervise or block.** Hooks always reply `{}`; ambiguous errors warn without forcing a switch; accounts with unknown model catalogs are never marked unsupported.
- **Desktop app never touches raw account data directly.** The shell only delegates through `agy-core` CLI commands, and the frontend only accesses the backend through `bridge`.
- **Business rules live in `domain`.** `domain` depends on neither React, Zustand, nor the backend, making quota/catalog/session logic independently unit-testable and kept in parity with Python (`MODEL_CATALOG_SYSTEM.md`).
- **User-facing strings are written for humans.** `UserFacingError` separates human messages from technical log details, enforced by `test_user_copy.py`.
- **Automated tests never touch real `agy` or external Google endpoints.** `tests/__init__.py` points `probe.AGY_BIN` and the probe homes' installation id to a nonexistent path, so a probe a test forgot to fake fails loudly; real-binary checks live in manually run `e2e_*.py` scripts and `--selftest`, which run `agy` in a sandbox against `fakecloud`, a loopback stand-in that only returns canned answers.
- **Code quality enforced by tooling.** `ruff` (including `RUF`, `UP`, `B`) & `mypy` (`strict`, `disallow_any_explicit`); ESLint (`strictTypeChecked`, no `any`) & strict `tsc`; Clippy `all`. Keep files concise (target ≤ 400 lines).
