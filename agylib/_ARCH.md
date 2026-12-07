# agylib — Python Core

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

Pure Python standard-library core managing Keychain slots and quotas, per-account model catalogs, terminal session supervision (`supervisor`, behind desktop sessions and `agy-auto`), hooks, and `agy-core` RPC/streaming commands.
Both terminal entrypoints (`bin`) and the desktop app run on top of it; the desktop app communicates exclusively through `agy-core` JSON outputs and the `launch` terminal session.
Cross-module designs are documented in [MODEL_CATALOG_SYSTEM.md](MODEL_CATALOG_SYSTEM.md) and [ACCOUNT_ROTATION_SYSTEM.md](ACCOUNT_ROTATION_SYSTEM.md). Bugs of the account rotation, and the desktop start-up bug found while installing its fixes, are logged per seven days, starting with [ACCOUNT_ROTATION_20261204_20261210_BUGFIX_LOG.md](ACCOUNT_ROTATION_20261204_20261210_BUGFIX_LOG.md).

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `ACCOUNT_ROTATION_20261204_20261210_BUGFIX_LOG.md` | Doc | Bug log of the account rotation for 2026-12-04 to 2026-12-10, plus the desktop start-up bug met while installing its fixes: which builds had each bug, what each fix solved, missed or caused, and how to avoid it again. | — |
| `ACCOUNT_ROTATION_SYSTEM.md` | Doc | Account rotation architecture: exhaustion detection, rotation groups, selection, slot swapping, and pinned vs. automatic modes. | — |
| `MODEL_CATALOG_SYSTEM.md` | Doc | Per-account model catalog design: data sources, cache cadence, and selection rules across launch, handoff, and UI. | — |
| `__init__.py` | Helper | Package entrypoint; validates Python minimum version on import with a clear error message. | ✅ |
| `_platform/` | Submodule | `_platform` — Platform abstraction (`contracts`, `darwin`, `darwin_app`, `darwin_proc`, `darwin_pty`, `win32`, `win32_cred`, `win32_proc`, `win32_conpty`) isolating OS Keychain/WinCred, flock/LockFileEx, PTY/ConPTY, signals/process trees, the Antigravity app's process control (macOS only), paths, and the system `curl`. | [_ARCH.md](_platform/_ARCH.md) |
| `accounts.py` | Core | Isolated CLI file slot (`FileTokenSlot`), encrypted Keychain/WinCred backups (`gemini-agy-backup`), Day-1 migration, fresher token harvesting, roster loading, and cross-process slot lock. | ✅ |
| `add_account.py` | Core | Zero-interference account onboarding: runs `agy --gemini_dir <temp>` with `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and keyring bypass marker to drive Google OAuth login and save backup + roster without locking/clearing active slots. | ✅ |
| `account_probe.py` | Core | Asks the official `agy` for one account's quota and model list inside that account's private probe home, and judges how the run ended (quota, refusal, login prompt, timeout). | ✅ |
| `agy_process.py` | Core | `agy` PTY subprocess wrapper for CLI `agy-auto`: starts `agy` with event files (and its status line routed through the live-quota helper), stops gracefully, and reaps child helper processes. | ✅ |
| `agy_release.py` | Helper | What is known about `agy`'s releases: the installed version (`agy --version`, with `agy`'s self-update off while asking), the newest one (read with `curl` from the manifest `agy`'s own updater reads, so it is what `agy` would install), and whether `agy` looks for updates itself as these tools start it (off by default on Windows). Whatever fails is "unknown", never a wrong answer. | ✅ |
| `agy_watch.py` | Helper | `watch_agy`: what is kept an eye on beside an `agy` session, shared by desktop `launch` and `agy-auto` — the build check (`verify_in_background`) and the newer-`agy` reminder (`notify_updates_in_background`). | ✅ |
| `app_login.py` | Core | `AppLogin`: the only writer of the Antigravity app's login (`gemini/antigravity`); says which account the app is signed in as and hands it a saved login only while the login it replaces is still there, reading the value back to confirm; never creates or deletes the item and never retries a write. | ✅ |
| `app_switch.py` | Core | `AppSwitch`: the app switch the user asks for. Checks first (the app is signed in, the target has a saved login), leaves a running app alone until the user agreed to quit it, writes the login only after the whole app has ended, and opens the app again — also when the write failed. | ✅ |
| `argv.py` | Core | CLI argument inspection (supervision eligibility, flag presence) and construction of `--conversation` / `--model` resume arguments. | ✅ |
| `backoff.py` | Core | Failure backoff curve shared across quota probing and catalog fetching so a failing account is not probed on every refresh. | ✅ |
| `build_record.py` | Helper | Which `agy` build the hook self-test judged last and what it found: a build is told apart by its executable's size and modification time, and the verdict sits in one atomically replaced file. | ✅ |
| `build_verifier.py` | Core | Judges an `agy` build that has not passed yet while a session runs (desktop `launch` and `agy-auto`): on a background thread, one process at a time, a first failure tried once more, silent when the build passes, one desktop notification the first time it does not, looked at again at later starts, and abandoned the moment the session ends. | ✅ |
| `catalog.py` | Core | Per-account model catalog persistence, fetch timestamps, and consecutive failure tracking (`agy models`). | ✅ |
| `cli_account.py` | Helper | CLI account commands: `agy-who` and `agy-use` to print or switch the active `agy` login. | ✅ |
| `cli_app.py` | Core | The `agy-core` commands about the Antigravity app: `app-switch <email> [--quit-running]` (the user's agreement to quit a running app is a flag, never assumed) and the `app_email` the account list reports. | ✅ |
| `cli_auto.py` | Core | `agy-auto` CLI entrypoint: decides supervision eligibility (a rotation group with two accounts, and a current account that has one to switch to), handles hook installation, `--selftest`, and `--status`, and runs the background build check and newer-`agy` reminder (`watch_agy`) beside every supervised session. | ✅ |
| `cli_core.py` | Core | `agy-core` CLI entrypoint backing the desktop app: single-JSON short commands (including `app-switch` and `group`, which puts an account in a rotation group), streaming JSONL tasks (`refresh`, `add-account`), and command parsing for the session commands. | ✅ |
| `cli_env.py` | Core | The injectable `Environment` (files, stores, keychains, the Antigravity app's process control where the platform has one, the build record, the update notice), the command handler type, JSON emission and journaling of user-facing errors shared by every `agy-core` command. | ✅ |
| `cli_quota.py` | Helper | `agyq` quota overview CLI displaying single or multi-account cached/live quota matrices. | ✅ |
| `cli_sessions.py` | Core | `agy-core launch`, the terminal session the desktop app runs in its PTY: picks the starting account and working directory, prunes old launch logs, hands over to the supervisor (the background build check and newer-`agy` reminder running beside it), and reports through a status file. | ✅ |
| `conversation_meta.py` | Core | Conversation metadata reader listing recent conversations, IDs, titles, and structured 401/network errors from `agy` logs and SQLite summaries. | ✅ |
| `errors.py` | Helper | User-facing error base class separating readable UI/CLI copy from internal log details. | ✅ |
| `events.py` | Core | Stop hook event parser classifying quota exhaustion and auth/network failures via incremental line tailing. | ✅ |
| `fakecloud.py` | Helper | Loopback stand-in for agy's Cloud Code server: canned answers only, quota exhaustion on model calls (which it counts), nothing forwarded, nothing written to the terminal even when `agy` hangs up mid-exchange; used for hook contract self-testing and end-to-end checks. | ✅ |
| `guard.py` | Core | Unsupervised session warning emitter ensuring minimal startup latency and non-blocking execution. | ✅ |
| `hooks.py` | Core | Installs, checks, and uninstalls `agy-auto`'s `Stop` and `PreInvocation` entries in `~/.gemini/config/hooks.json` and maintains `cache/antigravity-keyring-unavailable`. | ✅ |
| `inventory.py` | Core | Builds desktop account inventory snapshots combining login presence, rotation group, tier, quotas (flagging cached ones that must be checked again), model catalogs, and the account the Antigravity app uses when it is known. | ✅ |
| `journal.py` | Helper | Best-effort rotation audit logger and macOS desktop notification dispatcher. | ✅ |
| `launch.py` | Core | Account selector (a pinned account, or the best member of an `auto:<group>` rotation group), startup log authentication verifier, and slot restoration helpers shared by the supervisors. | ✅ |
| `live_quota.py` | Core | `LiveQuota`: folds the quota in a supervised session's status payloads into the quota cache (so the account in use needs no probe) and routes agy's status line through the helper; off on Windows. | ✅ |
| `paths.py` | Helper | Canonical filesystem paths for CLI token files, keyring-bypass markers, caches, locks, the roster and rotation groups, probe homes, live payloads, logs, and binaries shared across tools. | ✅ |
| `probe.py` | Core | Runs the official `agy` headless (`usage --json`, `models`, the hook self-test's prompts) in a private gemini dir, with extra environment variables and a working folder when asked: intercepts browser OAuth prompts, takes the output as soon as it is complete, stops the whole process tree on timeout or cancel, and judges how the run ended. | ✅ |
| `probe_home.py` | Core | `ProbeHome`: one persistent private gemini dir per account where `agy usage` runs, with its own login that agy refreshes in place, mutual exclusion per home, and no session slot involved. | ✅ |
| `proctree.py` | Helper | Process tree inspection and cleanup ensuring stopped `agy` runs leave no orphan helper processes and detecting live detached children. | ✅ |
| `quota.py` | Core | Quota domain structures, the names of the four quota buckets, and parser for `agy usage --json` reports. | ✅ |
| `refresh.py` | Core | Quota & model refresh coordinator: runs the official `agy` for each due account, or for each whose newest answer is not a quota report when the caller needs one (single-flight, at most two at once, one retry pass, cancellable), in its probe home and flushes per-account results, without touching the session slot or `slot.lock`. | ✅ |
| `render.py` | Helper | Terminal renderer producing color/plain single-account and multi-account quota matrix views. | ✅ |
| `roster.py` | Helper | Atomic roster editor (`agy-accounts.txt`); removing an account also takes it out of its rotation group. | ✅ |
| `rotation_groups.py` | Core | The user's rotation groups (`agy-rotation-groups.json`, `{e-mail: group}`): which accounts a session may switch between, the group name rules (normalized here alone), saving and forgetting assignments (edits take turns under a lock, so none is lost), and the one-time takeover of the retired manual-only list. | ✅ |
| `selection.py` | Core | Account selection engine filtering capable candidates and ranking them by family quota (a known refusal ranks last, never away); takes a fresh quota report as it is, asks again for anything else, falls back to the last good report that showed some quota (marked unconfirmed), reports candidates it could not judge, or, when every candidate showed none, hands back what each showed (`Shortfall`), and stops promptly when the session is told to. | ✅ |
| `selftest.py` | Helper | End-to-end hook contract check: runs the installed `agy` twice against `fakecloud` in a throwaway sandbox gemini dir (agy's self-update off, the copied login deleted with the sandbox) and reports which build the verdict is about, or none when the build could not be judged; `agy-auto --selftest` runs it by hand and records the verdict. | ✅ |
| `session_status.py` | Core | Atomic status helpers shared by CLI supervision. | ✅ |
| `state_file.py` | Helper | Shared helpers for the small JSON state files: an object read back or none, replaced atomically through a staged file, and a non-blocking exclusive lock so one process at a time does a job (the build record, the update notice and the rotation groups). | ✅ |
| `status.py` | Helper | Process inspector behind `agy-auto --status` distinguishing supervised (`agy-auto`, `agy-core launch`) and plain `agy` processes, and listing the rotation groups. | ✅ |
| `statusline.py` | Helper | The status-line helper script and the `--settings` value that puts it in front of the user's own status line, keeping that line's command, padding and stacking. | ✅ |
| `supervisor.py` | Core | CLI `agy-auto` supervisor driving PTY execution, quota exhaustion handoffs within the exhausted account's rotation group, pinned vs. auto policies, circuit breaking, slot restoration, and the live-quota follower. | ✅ |
| `supervisor_messages.py` | Helper | User-facing terminal/status notices emitted when quota is exhausted or switching occurs, saying whether the remaining quota of the new account was confirmed. | ✅ |
| `supervisor_settings.py` | Helper | Timing thresholds and retry parameters for supervised sessions. | ✅ |
| `terminal.py` | Helper | Terminal TTY restoration helpers guarding against crashed `agy` runs leaving raw mode active. | ✅ |
| `termination.py` | Helper | Signal handlers turning `SIGTERM` / `SIGHUP` into clean unwinds so borrowed Keychain slots are never left behind. | ✅ |
| `token_slot.py` | Helper | Atomic `0600` CLI file slot backend (`FileTokenSlot` / `MemoryTokenSlot`), login payload codecs (`format_file_slot` / `format_backup_payload` / `token_signature`), and keyring-bypass marker management. | ✅ |
| `turn_tracker.py` | Core | Tracks conversation ID, title, turn busy/idle state, detached background scripts, and connection diagnostics for CLI `agy-auto`. | ✅ |
| `update_notice.py` | Core | Tells the user, once per version across all sessions, that a newer `agy` is out and what they can do: on a background thread that looks at session start and hourly, it announces a newer `agy` already installed (reopen the session) or, when `agy` will not install it itself, one to install by hand (`agy update`); it waits while `agy` can still install it by itself, says nothing when a version cannot be read, remembers the announcement before showing it, and never reaches the session. | ✅ |
| `usage_cache.py` | Core | Persistent quota cache tracking tiered freshness TTLs (30 min for reports and refused locations, a day only for an account's own refusal), consecutive failure backoffs, stale fallback views, and one-time re-probing of everything another cache version wrote. | ✅ |

## Module Dependencies

- Depends on: [`agylib/_platform`](_platform/_ARCH.md)
- Used by: [`bin`](../bin/_ARCH.md), [`tests`](../tests/_ARCH.md)
- External libraries: None (Python standard library only)
