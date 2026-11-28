# Account Rotation Design

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Module: [agylib](_ARCH.md) · Related Design: [MODEL_CATALOG_SYSTEM.md](MODEL_CATALOG_SYSTEM.md)

## Design Goals

- **Keep work flowing when quota runs out.** `agy` reads its login once at startup and cannot hot-swap credentials in-process. A parent supervisor (`Supervisor`, behind both desktop sessions and `agy-auto`) therefore monitors `agy`, stops the current child cleanly when quota is exhausted, writes another healthy account's backup into the isolated CLI file slot (`~/.gemini/antigravity-cli/antigravity-oauth-token`), and restarts `agy` on the same conversation ID (`--conversation=<id>`) with a continuation prompt.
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
    sup --> agyp["AgyProcess (PTY)"]
    agyp -->|"Stop event"| hook["bin/agy-auto-hook"]
    hook -->|"AGY_AUTO_EVENTS file (truncated per spawn)"| tail["EventTail → classify"]
    tail --> sup
    sup -->|"Quota exhausted"| pick["selection.pick_account<br/>direct HTTPS probing of backups"]
    pick --> probe["cloud_probe + refresh.probe_token"]
    sup --> store["AccountStore<br/>Isolated CLI file slot + backups + lock"]
    sup -->|"After an automatic switch"| applogin["AppLoginSync<br/>Guarded writer of the app login"]
    probe -.->|"Refreshed access token → backup only"| store
```

## Core Components

| Component | Location | Responsibility |
| --- | --- | --- |
| `AccountStore` / `FileTokenSlot` | [accounts.py](accounts.py), [token_slot.py](token_slot.py) | Isolated `0600` CLI file active slot, per-account Keychain backups, token harvesting, and cross-process slot lock |
| `AppLoginSync` | [app_login.py](app_login.py) | The only writer of the Antigravity app's login (Keychain `gemini/antigravity`); moves it along with an automatic switch under strict guards |
| `probe_account` / `cloud_parse` | [cloud_probe.py](cloud_probe.py), [cloud_parse.py](cloud_parse.py) | Direct Google OAuth2 + Cloud Code `v1internal` HTTPS prober & pure parsers (zero `agy` spawns) |
| `refresh_access_token` | [cloud_auth.py](cloud_auth.py) | Trades a saved refresh token for an access token by trying every candidate OAuth client; tells a rejected login (`auth_failed`) from "no client could judge it" (plain `error`) |
| `user_agent` | [cloud_identity.py](cloud_identity.py) | The `User-Agent` of the installed `agy`, which every Cloud Code request must carry |
| `AccountQuota` / `parse_usage` | [quota.py](quota.py) | Quota domain structures and `/usage` fallback parser |
| `UsageCache` | [usage_cache.py](usage_cache.py) | Per-account probe history, tiered TTL freshness, and stale fallback |
| `retry_delay` | [backoff.py](backoff.py) | Exponential backoff shared by quota probing and model catalog fetching |
| `refresh_stale` / `probe_token` | [refresh.py](refresh.py) | Concurrent lock-free probing of stale quotas (and due model catalogs), plus backup sync |
| `classify` / `EventTail` | [events.py](events.py) | Incremental reading and classification of Stop hook payloads |
| `hooks` | [hooks.py](hooks.py) | Installs and verifies `Stop` and `PreInvocation` hooks |
| `Supervisor` | [supervisor.py](supervisor.py) | CLI `agy-auto` supervisor orchestrating PTY monitoring, handoff, resumption, and circuit breaking |
| `AgyProcess` | [agy_process.py](agy_process.py) | PTY subprocess spawning, graceful termination, and descendant reaping for CLI `agy-auto` |
| `pick_account` / `Need` | [selection.py](selection.py) | Selects the next account when quota is exhausted |
| `choose_account` / `wait_authenticated` | [launch.py](launch.py) | Selects starting account and verifies authenticated login from logs |

## Technical Details

### Isolated CLI Slot, Backups & Locking

- `agy` CLI sessions receive `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` and maintain `cache/antigravity-keyring-unavailable` so `agy` reads/writes only `~/.gemini/antigravity-cli/antigravity-oauth-token` (`0600` UTF-8 JSON, `"auth_method": "consumer"`). Per-account encrypted backups live in Keychain service `gemini-agy-backup` keyed by email, and Keychain `gemini/antigravity` (the Antigravity app's login) is read once for Day-1 migration and otherwise written only by `AppLoginSync` (next section).
- Before switching, clearing, or probing, `AccountStore` harvests any fresher in-place refreshed `access_token`/`expiry` (strictly newer expiry, matching `refresh_token`) from the CLI file slot back into `gemini-agy-backup`.
- All CLI file slot mutations acquire a cross-process lock (`AccountStore.locked`), which the kernel releases automatically if the holder dies. Only session startup/handoff paths acquire `slot.lock`; quota refreshes and `add-account` never block on or acquire `slot.lock`, and probes never touch the active CLI slot.

### The Antigravity App's Login

`gemini/antigravity` is the app's own login item, so the manager writes it in exactly one place:

- **Callers**: `Supervisor._switch` calls `AppLoginSync.follow(previous, chosen, rotation)` once the resumed `agy` is up. Pinned sessions never reach it, so a manual switch (reopening the session on a chosen account) leaves the login alone.
- **Guards** (any failure leaves the item untouched and journals `没有同步 app 登录：<reason>`): both accounts are in the rotation list read at that moment; the app is currently signed in as `previous`; the backup of `chosen` exists; the item did not change between the check and the write (the credential store has no compare-and-swap, so it is read again right before writing); the written value reads back identical. A failed read-back is reported and never retried, because a second write could land on top of a login the user just made.
- **Never raises**: credential-store failures are reported in the journal and the session continues.
- **Single-writer guard**: `SingleWriterTest` in [test_app_login.py](../tests/test_app_login.py) fails if any other module spells the item's location or performs a different set of operations on it.
- **Limit**: the new login is guaranteed to be in the Keychain; whether an already-running app notices it without a restart is up to the app.

### Direct Cloud Code Quota Probing & Cache

- `cloud_probe.probe_account` refreshes expired OAuth access tokens (or retries once on 401 across `loadCodeAssist`, `retrieveUserQuotaSummary`, `fetchUserInfo`, and `fetchAvailableModels`) through `cloud_auth.refresh_access_token` and queries Cloud Code `v1internal` concurrently via `cloud_transport`'s native Keep-Alive HTTPS pool (or OS `curl` for SOCKS/HTTPS proxies), saving refreshed access tokens back to `gemini-agy-backup`.
- OAuth client search (`cloud_auth.refresh_access_token`): Google only honours a refresh token for the client that issued it, and `agy` embeds its client ids and secrets as two unpaired lists, so every (id, secret) pair from `cloud_oauth` is a candidate and most are wrong by construction. A refused candidate (`invalid_client`, `unauthorized_client`, a deleted client, ...) only rules out that pair. The login is judged `auth_failed` only by an `invalid_grant` once no candidate succeeded; when no candidate could judge it at all the probe ends as a plain `error`, because signing in again would not fix that. The pair that worked is remembered per `agy` binary so the next refresh asks it first.
- Client identity (`cloud_identity.user_agent`): Cloud Code only serves callers that introduce themselves as the Antigravity CLI. Without that `User-Agent`, `loadCodeAssist` answers `ineligibleTiers` with `UNSUPPORTED_CLIENT` (even for accounts that are fine) and every other endpoint answers 403. The probe therefore sends `antigravity/cli/<version> (aidev_client; os_type=…; arch=…; auth_method=consumer)` with the version the installed `agy` reports, and the same `{"metadata": {"ideType": "ANTIGRAVITY"}}` body as `agy` (plus `mode: FULL_ELIGIBILITY_CHECK` to learn why an account is refused). `UNSUPPORTED_CLIENT` is parsed as a plain `error`: it says nothing about the account, so it is never shown as `ineligible`.
- `refresh_stale` runs up to 4 probes concurrently via `ThreadPoolExecutor`, flushing per-account results atomically with zero `agy` subprocess spawns and zero `slot.lock` contention.
- Cache TTL tiers (`usage_cache._lifetime`): `30m` for healthy/`no_keychain`, `24h` for `ineligible`/`unsupported_region`, exponential backoff (`60s` to `30m`) for transient failures.
- Nothing a cache file written by another `CACHE_VERSION` says is trusted: every entry is probed once more (`Entry.legacy`, shown to the app as `quota.recheck`, its failure count dropped), whatever its TTL or backoff says, because a version change means probing learned to judge differently. Bump `CACHE_VERSION` whenever that happens.

### Hooks & Supervision Boundaries

- Terminal `agy-auto`: supervises only when ≥2 pool accounts exist, invocation is an interactive long-lived session, and the active account is not marked manual-only; anything uncertain passes directly to stock `agy`.
- Desktop app: sessions are launched through `agy-core launch` inside a PTY, controlled explicitly via `--account <email|auto>`, `--model`, `--cwd` and `--resume`; switching a session to another account reopens its conversation with another `launch --resume`.
- `hooks.install` registers `agy-auto` hooks in `~/.gemini/config/hooks.json`: `Stop` ([agy-auto-hook](../bin/agy-auto-hook)) appends events to `AGY_AUTO_EVENTS`, and `PreInvocation` ([agy-auto-guard](../bin/agy-auto-guard)) emits a one-time notice in unsupervised terminal sessions. Both always reply `{}`.

## References

- Tests: [test_app_login.py](../tests/test_app_login.py), [test_supervisor.py](../tests/test_supervisor.py), [test_supervisor_anchor.py](../tests/test_supervisor_anchor.py), [test_supervisor_process.py](../tests/test_supervisor_process.py), [test_selection.py](../tests/test_selection.py), [test_events.py](../tests/test_events.py), [test_usage_cache.py](../tests/test_usage_cache.py), [test_refresh.py](../tests/test_refresh.py), [test_launch.py](../tests/test_launch.py), [test_hooks.py](../tests/test_hooks.py).
- Real-CLI manual verification: [e2e_tui.py](../tests/e2e_tui.py), [e2e_guard.py](../tests/e2e_guard.py).
