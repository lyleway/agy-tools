# agylib — Python Core

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

Pure Python standard-library core managing Keychain slots and quotas, per-account model catalogs, session supervision and account switching, hooks, and CLI commands.
Both terminal entrypoints (`bin`) and the desktop app run on top of it; the desktop app communicates exclusively through `agy-core` JSON outputs and line-delimited JSON events.
Cross-module designs are documented in the two architecture guides below:
[MODEL_CATALOG_SYSTEM.md](MODEL_CATALOG_SYSTEM.md) (Per-Account Model Catalog) and [ACCOUNT_ROTATION_SYSTEM.md](ACCOUNT_ROTATION_SYSTEM.md) (Account Rotation).

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `ACCOUNT_ROTATION_SYSTEM.md` | Doc | Account rotation architecture: exhaustion detection, selection, slot swapping, and pinned vs. automatic modes. | — |
| `MODEL_CATALOG_SYSTEM.md` | Doc | Per-account model catalog design: data sources, cache cadence, and selection rules across launch, handoff, and UI. | — |
| `__init__.py` | Helper | Package entrypoint; validates Python minimum version on import with a clear error message. | ✅ |
| `_platform/` | Submodule | Platform abstraction (`contracts`, `darwin`, `darwin_pty`, `win32`, `win32_cred`, `win32_proc`, `win32_conpty`) isolating OS Keychain/WinCred, flock/LockFileEx, PTY/ConPTY, signals/process trees, and paths. | — |
| `accounts.py` | Core | Keychain slot and account store: active `agy` slot, per-account login backups, roster/pool loading, and cross-process slot lock. | ✅ |
| `add_account.py` | Core | Account onboarding flow: clears a temporary slot to drive `agy`'s built-in Google OAuth login and saves backup + roster entries. | ✅ |
| `agy_process.py` | Core | `agy` subprocess wrapper: starts `agy` with event files, stops gracefully, and reaps child helper processes. | ✅ |
| `argv.py` | Core | CLI argument inspection and construction of `--conversation` / `--model` resume arguments. | ✅ |
| `backoff.py` | Core | Failure backoff curve shared across quota probing and catalog fetching to limit Keychain slot lock contention. | ✅ |
| `catalog.py` | Core | Per-account model catalog persistence, fetch timestamps, and consecutive failure tracking (`agy models`). | ✅ |
| `cli_account.py` | Helper | CLI account commands: `agy-who` and `agy-use` to print or switch the active `agy` login. | ✅ |
| `cli_auto.py` | Core | `agy-auto` CLI entrypoint: decides supervision eligibility and handles hook installation, `--selftest`, and `--status`. | ✅ |
| `cli_core.py` | Core | `agy-core` CLI entrypoint backing the desktop app: single-JSON short commands, streaming JSONL tasks, and supervised `launch`. | ✅ |
| `cli_quota.py` | Helper | `agyq` quota overview CLI displaying single or multi-account cached/live quota matrices. | ✅ |
| `cloud_relay.py` | Core | Read-only local loopback relay during `agy` probes, passively extracting subscription tier, region code, and model tags. | ✅ |
| `conversation_meta.py` | Core | Conversation metadata reader extracting conversation IDs, titles, run status, and structured 401/network errors from `agy` logs and summaries. | ✅ |
| `errors.py` | Helper | User-facing error base class separating readable UI/CLI copy from internal log details. | ✅ |
| `events.py` | Core | Stop hook event parser classifying quota exhaustion and auth/network failures via incremental line tailing. | ✅ |
| `fakecloud.py` | Helper | Local stub Cloud Code server returning quota exhaustion on model calls for hook contract self-testing. | ✅ |
| `guard.py` | Core | Unsupervised session warning emitter ensuring minimal startup latency and non-blocking execution. | ✅ |
| `hooks.py` | Core | Installs, checks, and uninstalls `agy-auto`'s `Stop` and `PreInvocation` entries in `~/.gemini/config/hooks.json`. | ✅ |
| `inventory.py` | Core | Builds desktop account inventory snapshots combining login presence, rotation state, tier, region, quotas, and model catalogs. | ✅ |
| `journal.py` | Helper | Best-effort rotation audit logger and macOS desktop notification dispatcher. | ✅ |
| `launch.py` | Core | Session startup orchestrator selecting initial account, verifying authenticated email from logs, and restoring the Keychain slot. | ✅ |
| `paths.py` | Helper | Canonical filesystem paths for caches, locks, rosters, logs, and binaries shared across tools. | ✅ |
| `probe.py` | Core | Isolated `agy` probing runner capturing quotas/models, intercepting browser OAuth prompts, and supporting background yielding. | ✅ |
| `proctree.py` | Helper | Process tree inspection and cleanup ensuring stopped `agy` runs leave no orphan helper processes and detecting live detached background script children. | ✅ |
| `quota.py` | Core | Quota domain structures and parser for `agy /usage` reports. | ✅ |
| `refresh.py` | Core | Sequential quota & model refresh coordinator flushing per-account updates immediately and yielding on slot contention. | ✅ |
| `render.py` | Helper | Terminal renderer producing color/plain single-account and multi-account quota matrix views. | ✅ |
| `roster.py` | Helper | Atomic roster and manual-only list editors (`accounts.txt` / `manual_only.txt`). | ✅ |
| `selection.py` | Core | Account selection engine filtering capable candidates, skipping refused accounts, and ranking by family quota. | ✅ |
| `selftest.py` | Helper | End-to-end hook contract verifier running real `agy` against `fakecloud`. | ✅ |
| `session_status.py` | Core | Atomic JSON writer tracking per-session phase, model, account, and status messages for the desktop app. | ✅ |
| `status.py` | Helper | Process inspector behind `agy-auto --status` distinguishing supervised and plain `agy` processes. | ✅ |
| `supervisor.py` | Core | Session supervisor driving execution, quota exhaustion handoffs, pinned vs. auto policies, circuit breaking, and slot restoration. | ✅ |
| `supervisor_messages.py` | Helper | User-facing terminal/status notices emitted when quota is exhausted or switching occurs. | ✅ |
| `supervisor_settings.py` | Helper | Timing thresholds and retry parameters for supervised sessions. | ✅ |
| `terminal.py` | Helper | Terminal TTY restoration helpers guarding against crashed `agy` runs leaving raw mode active. | ✅ |
| `termination.py` | Helper | Signal handlers turning `SIGTERM` / `SIGHUP` into clean unwinds so borrowed Keychain slots are never left behind. | ✅ |
| `turn_tracker.py` | Core | Tracks conversation ID, title, turn busy/idle state, detached background scripts, and connection diagnostics for supervised sessions. | ✅ |
| `usage_cache.py` | Core | Persistent quota cache tracking tiered freshness TTLs, consecutive failure backoffs, and stale fallback views. | ✅ |

## Module Dependencies

- Depends on: None
- Used by: [`bin`](../bin/_ARCH.md), [`tests`](../tests/_ARCH.md)
- External libraries: None (Python standard library only)

## Session Activity Truth Model & Bug Registry

Live session activity (`busy` vs `idle` in `session_status.py`) must combine three orthogonal signals because `agy`'s SQLite summary cache (`conversation_summaries.db`) is eventually consistent:

1. **Startup / Resume Isolation**: Persisted `status = CASCADE_RUN_STATUS_RUNNING` and `not_fully_idle = 1` rows from crashed or killed runs remain stale on disk. Startup UI phase `starting` must stay `stopped` in `statePresentation`, and `Supervisor` rejects initial DB `RUNNING`/`not_fully_idle=1` until this launch sees a real turn start.
2. **Instant Turn Start Without DB Blocking**: `ConversationLogTail` matches `Forwarding user message to conversation`, `Sending user message to conversation`, and `:streamGenerateContent` (avoiding local `/help` commands and idle `GetConversationDetail (active=false)`), immediately lighting `busy` even when SQLite lags on `IDLE`, emits `CASCADE_RUN_STATUS_BUSY`, or hits transient read locks.
3. **Detached Background Scripts (`fullyIdle: false`)**: When `agy` pauses a model turn with `StopEvent(fullyIdle: false)` while a long script continues in the background, `agy` can reset SQLite `not_fully_idle` back to `0` before the script finishes. `Supervisor` baselines startup detached children (`proctree.detached_children`) and tracks new `PPID == agy.pid && PGID != agy_pgid` children spawned before `fullyIdle: false` (`proctree.live_pids`), excluding MCP servers that share `agy`'s process group.
