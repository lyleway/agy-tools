# agylib — Python Core

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

Pure Python standard-library core managing Keychain slots and quotas, per-account model catalogs, terminal session supervision (`supervisor`, behind desktop sessions and `agy-auto`), an `agy acp` session supervisor (`acp_*`, `acp-session`) that the desktop app does not use, hooks, and `agy-core` RPC/streaming commands.
Both terminal entrypoints (`bin`) and the desktop app run on top of it; the desktop app communicates exclusively through `agy-core` JSON outputs and the `launch` terminal session.
Cross-module designs are documented in [MODEL_CATALOG_SYSTEM.md](MODEL_CATALOG_SYSTEM.md) and [ACCOUNT_ROTATION_SYSTEM.md](ACCOUNT_ROTATION_SYSTEM.md).

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `ACCOUNT_ROTATION_SYSTEM.md` | Doc | Account rotation architecture: exhaustion detection, selection, slot swapping, and pinned vs. automatic modes. | — |
| `MODEL_CATALOG_SYSTEM.md` | Doc | Per-account model catalog design: data sources, cache cadence, and selection rules across launch, handoff, and UI. | — |
| `__init__.py` | Helper | Package entrypoint; validates Python minimum version on import with a clear error message. | ✅ |
| `_platform/` | Submodule | Platform abstraction (`contracts`, `darwin`, `darwin_proc`, `darwin_pty`, `win32`, `win32_cred`, `win32_proc`, `win32_conpty`) isolating OS Keychain/WinCred, flock/LockFileEx, PTY/ConPTY, signals/process trees, and paths. | — |
| `accounts.py` | Core | Isolated CLI file slot (`FileTokenSlot`), encrypted Keychain/WinCred backups (`gemini-agy-backup`), Day-1 migration, fresher token harvesting, roster/pool loading, and cross-process slot lock. | ✅ |
| `acp_client.py` | Core | Cross-platform JSON-RPC 2.0 stdio client driving `agy acp --stdio` with concurrent request routing, server request callbacks, stderr draining, and process-tree reaper cleanup. | ✅ |
| `acp_commands.py` | Core | NDJSON stdin command parser, dispatcher (`prompt`, `cancel`, `set_config`, `permission_reply`, `elicitation_reply`, `switch_account`, `set_mode`, `list_files`, `shutdown`), and non-blocking coalesced `WorkspaceFileSearch` worker. | ✅ |
| `acp_runtime.py` | Core | `agy acp` handshake & session setup (`initialize`, `session/new`, `session/load`, `session/resume`), per-spawn truncated event files, config option sync, and ACP event mapping. | ✅ |
| `acp_session_helpers.py` | Helper | Pure ACP helpers: config state normalization, quota 429 tail chunk detection, multimodal content block builder, and bounded workspace `@` file listing. | ✅ |
| `acp_supervisor.py` | Core | Desktop ACP session supervisor orchestrating Keychain slot locking, immediate `ready` emission, credential grace settlement, and live worker serialization. | ✅ |
| `acp_turn.py` | Core | Prompt execution loop with mid-turn 429 detection, trailing quota chunk suppression count, circuit breaking, and seamless `session/resume` account rotation. | ✅ |
| `add_account.py` | Core | Zero-interference account onboarding: runs `agy --gemini_dir <temp>` with `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and keyring bypass marker to drive Google OAuth login and save backup + roster without locking/clearing active slots. | ✅ |
| `agy_process.py` | Core | `agy` PTY subprocess wrapper for CLI `agy-auto`: starts `agy` with event files, stops gracefully, and reaps child helper processes. | ✅ |
| `app_login.py` | Core | `AppLoginSync`: the only writer of the Antigravity app's login (`gemini/antigravity`); after an automatic switch it moves the app to the chosen account only when both accounts are in the rotation list, the app is still on the exhausted one, and the value is unchanged and read back identical. | ✅ |
| `argv.py` | Core | CLI argument inspection and construction of `--conversation` / `--model` resume arguments. | ✅ |
| `backoff.py` | Core | Failure backoff curve shared across quota probing and catalog fetching to limit Keychain slot lock contention. | ✅ |
| `catalog.py` | Core | Per-account model catalog persistence, fetch timestamps, and consecutive failure tracking (`agy models`). | ✅ |
| `cli_account.py` | Helper | CLI account commands: `agy-who` and `agy-use` to print or switch the active `agy` login. | ✅ |
| `cli_auto.py` | Core | `agy-auto` CLI entrypoint: decides supervision eligibility and handles hook installation, `--selftest`, and `--status`. | ✅ |
| `cli_core.py` | Core | `agy-core` CLI entrypoint backing the desktop app: single-JSON short commands, streaming JSONL tasks (`refresh`, `add-account`), and command parsing for the session commands. | ✅ |
| `cli_env.py` | Core | The injectable `Environment` (files, stores, keychains), the command handler type, JSON emission and journaling of user-facing errors shared by every `agy-core` command. | ✅ |
| `cli_quota.py` | Helper | `agyq` quota overview CLI displaying single or multi-account cached/live quota matrices. | ✅ |
| `cli_sessions.py` | Core | The session commands of `agy-core`: `launch` (terminal session run by the desktop app, reporting through a status file) and `acp-session`; both pick the starting account and working directory, prune old launch logs, and hand over to a supervisor. | ✅ |
| `cloud_oauth.py` | Helper | Cached runtime discovery and fingerprint-based binary scan of desktop OAuth client credentials. | ✅ |
| `cloud_parse.py` | Core | Pure parsers mapping Cloud Code `v1internal` JSON responses into normalized quotas and available model lists. | ✅ |
| `cloud_probe.py` | Core | Direct Cloud Code quota/capability HTTPS prober reusing each account's saved refresh token without spawning `agy`. | ✅ |
| `cloud_relay.py` | Core | Read-only local loopback relay during `agy` probes, passively extracting subscription tier, region code, and model tags. | ✅ |
| `cloud_transport.py` | Helper | Keep-Alive HTTPS connection pool and OS `curl` proxy transport for Cloud Code & OAuth requests. | ✅ |
| `conversation_meta.py` | Core | Conversation metadata reader listing recent conversations, IDs, titles, and structured 401/network errors from `agy` logs and SQLite summaries. | ✅ |
| `errors.py` | Helper | User-facing error base class separating readable UI/CLI copy from internal log details. | ✅ |
| `events.py` | Core | Stop hook event parser classifying quota exhaustion and auth/network failures via incremental line tailing. | ✅ |
| `fakecloud.py` | Helper | Local stub Cloud Code server returning quota exhaustion on model calls for hook contract self-testing. | ✅ |
| `guard.py` | Core | Unsupervised session warning emitter ensuring minimal startup latency and non-blocking execution. | ✅ |
| `hooks.py` | Core | Installs, checks, and uninstalls `agy-auto`'s `Stop` and `PreInvocation` entries in `~/.gemini/config/hooks.json` and maintains `cache/antigravity-keyring-unavailable`. | ✅ |
| `inventory.py` | Core | Builds desktop account inventory snapshots combining login presence, rotation state, tier, region, quotas, and model catalogs. | ✅ |
| `journal.py` | Helper | Best-effort rotation audit logger and macOS desktop notification dispatcher. | ✅ |
| `launch.py` | Core | Account selector, startup log authentication verifier (`signed_in_as`), and slot restoration helpers shared by CLI and ACP supervisors. | ✅ |
| `paths.py` | Helper | Canonical filesystem paths for CLI token files, keyring-bypass markers, caches, locks, rosters, logs, and binaries shared across tools. | ✅ |
| `probe.py` | Core | Isolated `agy` probing runner capturing quotas/models, intercepting browser OAuth prompts, and supporting background yielding. | ✅ |
| `proctree.py` | Helper | Process tree inspection and cleanup ensuring stopped `agy` runs leave no orphan helper processes and detecting live detached children. | ✅ |
| `quota.py` | Core | Quota domain structures and parser for `agy /usage` reports. | ✅ |
| `refresh.py` | Core | Concurrent (`ThreadPoolExecutor`) direct-HTTP quota & model refresh coordinator harvesting fresher CLI tokens, updating refreshed Keychain backups, and flushing per-account updates with zero `agy` spawns or `slot.lock` contention. | ✅ |
| `render.py` | Helper | Terminal renderer producing color/plain single-account and multi-account quota matrix views. | ✅ |
| `roster.py` | Helper | Atomic roster and manual-only list editors (`accounts.txt` / `manual_only.txt`). | ✅ |
| `selection.py` | Core | Account selection engine filtering capable candidates, skipping refused accounts, and ranking by family quota. | ✅ |
| `selftest.py` | Helper | End-to-end hook contract verifier running real `agy` against `fakecloud`. | ✅ |
| `session_status.py` | Core | Atomic status helpers shared by CLI supervision. | ✅ |
| `status.py` | Helper | Process inspector behind `agy-auto --status` distinguishing supervised (`agy-auto`, `agy-core launch`, `agy-core acp-session`) and plain `agy` processes. | ✅ |
| `supervisor.py` | Core | CLI `agy-auto` supervisor driving PTY execution, quota exhaustion handoffs, pinned vs. auto policies, circuit breaking, and slot restoration. | ✅ |
| `supervisor_messages.py` | Helper | User-facing terminal/status notices emitted when quota is exhausted or switching occurs. | ✅ |
| `supervisor_settings.py` | Helper | Timing thresholds and retry parameters for supervised sessions. | ✅ |
| `terminal.py` | Helper | Terminal TTY restoration helpers guarding against crashed `agy` runs leaving raw mode active. | ✅ |
| `termination.py` | Helper | Signal handlers turning `SIGTERM` / `SIGHUP` into clean unwinds so borrowed Keychain slots are never left behind. | ✅ |
| `token_slot.py` | Helper | Atomic `0600` CLI file slot backend (`FileTokenSlot` / `MemoryTokenSlot`), login payload codecs (`format_file_slot` / `format_backup_payload` / `token_signature`), and keyring-bypass marker management. | ✅ |
| `turn_tracker.py` | Core | Tracks conversation ID, title, turn busy/idle state, detached background scripts, and connection diagnostics for CLI `agy-auto`. | ✅ |
| `usage_cache.py` | Core | Persistent quota cache tracking tiered freshness TTLs, consecutive failure backoffs, and stale fallback views. | ✅ |

## Module Dependencies

- Depends on: None
- Used by: [`bin`](../bin/_ARCH.md), [`tests`](../tests/_ARCH.md)
- External libraries: None (Python standard library only)
