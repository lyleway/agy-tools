# Account Rotation Design

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Module: [agylib](_ARCH.md) · Related Design: [MODEL_CATALOG_SYSTEM.md](MODEL_CATALOG_SYSTEM.md)

## Design Goals

- **Keep work flowing when quota runs out.** `agy` reads its login once at startup and cannot hot-swap credentials in-process. A parent supervisor (`Supervisor` via PTY, behind both desktop sessions and `agy-auto`; `AcpSupervisor` via `agy acp --stdio` for the `acp-session` command, which the desktop app does not use) therefore monitors `agy`, stops the current child cleanly when quota is exhausted, writes another healthy account's backup into the isolated CLI file slot (`~/.gemini/antigravity-cli/antigravity-oauth-token`), and restarts `agy` on the same conversation ID (`session/resume` or `--conversation=<id>`) with a continuation prompt.
- **Never silently switch pinned sessions.** Sessions pinned to a specific account only notify on exhaustion instead of bypassing the user's choice.
- **Never alter `agy`'s own behavior.** Hooks always respond `{}`; whenever signals are ambiguous in CLI `agy-auto`, treat the session as unsupervised so `agy` runs identically to stock CLI.
- **Isolate CLI credentials from Antigravity IDE and always restore the CLI file slot.** Account backups live in OS Keychain / Credential Manager service `gemini-agy-backup`. Every CLI launch harvests any fresher in-place refreshed token back into `gemini-agy-backup` and restores the original CLI file login on exit (except after an intentional handoff). OS Keychain `gemini/antigravity` (the Antigravity app's login) is never deleted and is never touched by quota refreshes, session launches, pinned sessions, manual switches, or `add-account`.
- **An automatic switch may carry the Antigravity app's login along, but only inside the rotation list.** `AppLoginSync` is the single writer of `gemini/antigravity`. It moves the app from the account that just ran out to the account the session resumed on, and only while the app is still signed in as the former and both are rotation accounts. A login the user chose by hand (for example an account marked manual-only) is never overridden.

## Architecture

```mermaid
flowchart TB
    subgraph app["Desktop App (desktop)"]
        win["Window"] --> rs["Rust sessions<br/>PTY"]
    end
    rs -->|"agy-core launch"| launch["cli_sessions.launch"] --> sup["Supervisor"]
    cli["Terminal agy-auto"] --> auto["cli_auto._launch"] --> sup
    acpcli["agy-core acp-session<br/>(not used by the desktop app)"] --> acpsup["AcpSupervisor + AcpTurn + AcpClient"]
    acpsup -->|"agy acp --stdio"| agyc["agy acp process"]
    sup --> agyp["AgyProcess (PTY)"]
    agyc & agyp -->|"Stop event"| hook["bin/agy-auto-hook"]
    hook -->|"AGY_AUTO_EVENTS file (truncated per spawn)"| tail["EventTail → classify"]
    tail --> acpsup & sup
    acpsup & sup -->|"Quota exhausted"| pick["selection.pick_account<br/>direct HTTPS probing of backups"]
    pick --> probe["cloud_probe + refresh.probe_token"]
    acpsup & sup --> store["AccountStore<br/>Isolated CLI file slot + backups + lock"]
    acpsup & sup -->|"After an automatic switch"| applogin["AppLoginSync<br/>Guarded writer of the app login"]
    probe -.->|"Refreshed access token → backup only"| store
```

## Core Components

| Component | Location | Responsibility |
| --- | --- | --- |
| `AccountStore` / `FileTokenSlot` | [accounts.py](accounts.py), [token_slot.py](token_slot.py) | Isolated `0600` CLI file active slot, per-account Keychain backups, token harvesting, and cross-process slot lock |
| `AppLoginSync` | [app_login.py](app_login.py) | The only writer of the Antigravity app's login (Keychain `gemini/antigravity`); moves it along with an automatic switch under strict guards |
| `AcpClient` | [acp_client.py](acp_client.py) | Stdio JSON-RPC 2.0 client for `agy acp --stdio`, handling concurrent RPCs and server requests |
| `AcpSupervisor` / `acp_runtime` / `acp_turn` | [acp_supervisor.py](acp_supervisor.py), [acp_runtime.py](acp_runtime.py), [acp_turn.py](acp_turn.py) | ACP supervisor handling handshake, `session/load` & `session/resume`, auto-continue, and `suppress_quota_chunks` |
| `acp_commands` / `acp_session_helpers` | [acp_commands.py](acp_commands.py), [acp_session_helpers.py](acp_session_helpers.py) | Stdin NDJSON commands (`switch_account`, `set_config`, `permission_reply`, `elicitation_reply`, `list_files`) and multimodal helpers |
| `probe_account` / `cloud_parse` | [cloud_probe.py](cloud_probe.py), [cloud_parse.py](cloud_parse.py) | Direct Google OAuth2 + Cloud Code `v1internal` HTTPS prober & pure parsers (zero `agy` spawns) |
| `AccountQuota` / `parse_usage` | [quota.py](quota.py) | Quota domain structures and `/usage` fallback parser |
| `UsageCache` | [usage_cache.py](usage_cache.py) | Per-account probe history, tiered TTL freshness, and stale fallback |
| `retry_delay` | [backoff.py](backoff.py) | Exponential backoff shared by quota probing and model catalog fetching |
| `refresh_stale` / `probe_token` | [refresh.py](refresh.py) | Concurrent lock-free probing of stale quotas (and due model catalogs), plus backup sync |
| `classify` / `EventTail` | [events.py](events.py) | Incremental reading and classification of Stop hook payloads |
| `hooks` | [hooks.py](hooks.py) | Installs and verifies `Stop` and `PreInvocation` hooks |
| `Supervisor` | [supervisor.py](supervisor.py) | CLI `agy-auto` supervisor orchestrating PTY monitoring, handoff, resumption, and circuit breaking |
| `AgyProcess` | [agy_process.py](agy_process.py) | PTY subprocess spawning, graceful termination, and descendant reaping for CLI `agy-auto` |
| `pick_account` / `Need` | [selection.py](selection.py) | Selects the next account when quota is exhausted |
| `choose_account` / `signed_in_as` | [launch.py](launch.py) | Selects starting account and verifies authenticated login from logs |

## Technical Details

### Isolated CLI Slot, Backups & Locking

- `agy` CLI sessions receive `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and maintain `cache/antigravity-keyring-unavailable` so `agy` reads/writes only `~/.gemini/antigravity-cli/antigravity-oauth-token` (`0600` UTF-8 JSON, `"auth_method": "consumer"`). Per-account encrypted backups live in Keychain service `gemini-agy-backup` keyed by email, and Keychain `gemini/antigravity` (the Antigravity app's login) is read once for Day-1 migration and otherwise written only by `AppLoginSync` (next section).
- Before switching, clearing, or probing, `AccountStore` harvests any fresher in-place refreshed `access_token`/`expiry` (strictly newer expiry, matching `refresh_token`) from the CLI file slot back into `gemini-agy-backup`.
- All CLI file slot mutations acquire a cross-process lock (`AccountStore.locked`), which the kernel releases automatically if the holder dies. Only session startup/handoff paths acquire `slot.lock`; quota refreshes and `add-account` never block on or acquire `slot.lock`, and probes never touch the active CLI slot.

### The Antigravity App's Login

`gemini/antigravity` is the app's own login item, so the manager writes it in exactly one place:

- **Callers**: `Supervisor._switch` and `acp_turn.execute_prompt_loop` call `AppLoginSync.follow(previous, chosen, rotation)` once the resumed `agy` is up. Pinned sessions never reach it, and manual switches (`execute_manual_switch`) do not call it.
- **Guards** (any failure leaves the item untouched and journals `没有同步 app 登录：<reason>`): both accounts are in the rotation list read at that moment; the app is currently signed in as `previous`; the backup of `chosen` exists; the item did not change between the check and the write (the credential store has no compare-and-swap, so it is read again right before writing); the written value reads back identical. A failed read-back is reported and never retried, because a second write could land on top of a login the user just made.
- **Never raises**: credential-store failures are reported in the journal and the session continues.
- **Single-writer guard**: `SingleWriterTest` in [test_app_login.py](../tests/test_app_login.py) fails if any other module spells the item's location or performs a different set of operations on it.
- **Limit**: the new login is guaranteed to be in the Keychain; whether an already-running app notices it without a restart is up to the app.

### ACP Handoff Flow & Quota Suppression

1. **Per-spawn event isolation**: `acp_runtime.prepare_session_files` removes any prior `AGY_AUTO_EVENTS` file and recreates a clean empty file before spawning each `agy acp` child, preventing `EventTail` from re-reading prior account 429 Stop events after `session/resume`.
2. **Immediate `ready` emission**: `AcpSupervisor` emits the NDJSON `ready` event to its client right after ACP handshake & login confirmation, BEFORE the blocking `credential_grace_seconds` + `put_back` cleanup, so the client can send prompts immediately.
3. **Exhaustion detection**: During a prompt turn (`execute_prompt_loop`), quota exhaustion is detected either via the Stop hook `QUOTA` signal or structured ACP trailing `429` / `RESOURCE_EXHAUSTED` chunks (`is_quota_error_chunk`).
4. **Clean continuation**: If auto-rotation is enabled and a capable account is available, `AcpSupervisor` emits `turn_done` with `suppress_quota_chunks` (letting the client strip the duplicate trailing 429 error chunk), stops the exhausted child, swaps the isolated CLI file slot, executes `session/resume` on the new `agy acp` instance, and automatically sends `continue_prompt` in a fresh sub-turn (`auto_continued: true`, bounded by `_MAX_SWITCHES_PER_TURN`).

### Direct Cloud Code Quota Probing & Cache

- `cloud_probe.probe_account` refreshes expired OAuth access tokens (or retries once on 401 across `loadCodeAssist`, `retrieveUserQuotaSummary`, `fetchUserInfo`, and `fetchAvailableModels`) using cached desktop OAuth client credentials from `cloud_oauth` and queries Cloud Code `v1internal` concurrently via `cloud_transport`'s native Keep-Alive HTTPS pool (or OS `curl` for SOCKS/HTTPS proxies), saving refreshed access tokens back to `gemini-agy-backup`.
- `refresh_stale` runs up to 4 probes concurrently via `ThreadPoolExecutor`, flushing per-account results atomically with zero `agy` subprocess spawns and zero `slot.lock` contention.
- Cache TTL tiers (`usage_cache._lifetime`): `30m` for healthy/`no_keychain`, `24h` for `ineligible`/`unsupported_region`, exponential backoff (`60s` to `30m`) for transient failures.

### Hooks & Supervision Boundaries

- Terminal `agy-auto`: supervises only when ≥2 pool accounts exist, invocation is an interactive long-lived session, and the active account is not marked manual-only; anything uncertain passes directly to stock `agy`.
- Desktop app: sessions are launched through `agy-core launch` inside a PTY, controlled explicitly via `--account <email|auto>`, `--model`, `--cwd` and `--resume`; switching a session to another account reopens its conversation with another `launch --resume`. `agy-core acp-session` offers the same supervision over stdio JSON-RPC (live `switch_account` / `set_mode` commands), but the desktop app does not drive it.
- `hooks.install` registers `agy-auto` hooks in `~/.gemini/config/hooks.json`: `Stop` ([agy-auto-hook](../bin/agy-auto-hook)) appends events to `AGY_AUTO_EVENTS`, and `PreInvocation` ([agy-auto-guard](../bin/agy-auto-guard)) emits a one-time notice in unsupervised terminal sessions. Both always reply `{}`.

## References

- Tests: [test_app_login.py](../tests/test_app_login.py), [test_acp_app_login.py](../tests/test_acp_app_login.py), [test_acp_client.py](../tests/test_acp_client.py), [test_acp_supervisor.py](../tests/test_acp_supervisor.py), [test_supervisor.py](../tests/test_supervisor.py), [test_supervisor_anchor.py](../tests/test_supervisor_anchor.py), [test_supervisor_process.py](../tests/test_supervisor_process.py), [test_selection.py](../tests/test_selection.py), [test_events.py](../tests/test_events.py), [test_usage_cache.py](../tests/test_usage_cache.py), [test_refresh.py](../tests/test_refresh.py), [test_launch.py](../tests/test_launch.py), [test_hooks.py](../tests/test_hooks.py).
- Real-CLI manual verification: [e2e_tui.py](../tests/e2e_tui.py), [e2e_guard.py](../tests/e2e_guard.py).
