# tests — Python Test Suite

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

`unittest` suite covering unit and process-level behavior of `agylib`, scripted fake-`agy` supervisor scenarios, and golden output comparisons against real CLI fixtures.
`tests/__init__.py` ensures automated tests never invoke real `agy`; manual scripts verifying real `agy` (`e2e_*.py`) stay separate.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `__init__.py` | Helper | Package guard setting `probe.AGY_BIN` and `cloud_identity.AGY_BIN` to a nonexistent path and redirecting `cloud_probe` URLs to loopback so tests never reach real `agy` or external endpoints. | — |
| `core_command.py` | Helper | Isolated temporary filesystem & Keychain test harness shared by `agy-core` CLI tests. | — |
| `e2e_guard.py` | Manual | End-to-end check for the `guard` hook against real `agy`: `python -m tests.e2e_guard`. | — |
| `e2e_tui.py` | Manual | End-to-end PTY check for `agy-auto` against real `agy`: `python -m tests.e2e_tui`. | — |
| `fake_agy.py` | Helper | Scripted fake `agy` process used by supervisor and launch tests. | — |
| `fake_usage_agy.py` | Helper | Scripted fake `agy` for quota/model probing tests controlled via `FAKE_USAGE_MODE`. | — |
| `fixtures/agy_models_gemini4.txt` | Fixture | Sample `agy models` output for an account with Gemini 4 access. | — |
| `fixtures/agy_models_standard.txt` | Fixture | Sample `agy models` output for a standard account without Gemini 4 Neon/Carbon. | — |
| `fixtures/matrix_quotas.json` | Fixture | Sample multi-account input for matrix view rendering tests. | — |
| `fixtures/stop_quota_payload.json` | Fixture | Sample `Stop` hook JSON payload emitted when `agy` exhausts quota. | — |
| `fixtures/usage.json` | Fixture | Single-account usage report fixture matching `agy /usage`. | — |
| `fixtures/usage_gemini4.json` | Fixture | Sample `agy /usage` output for a Gemini 4-capable account. | — |
| `fixtures/usage_real.json` | Fixture | Captured real-account `agy /usage` JSON output. | — |
| `golden/matrix_color.bin` | Golden | Expected ANSI-colored matrix view terminal output. | — |
| `golden/matrix_plain.bin` | Golden | Expected plain non-TTY matrix view output. | — |
| `golden/single_color.bin` | Golden | Expected ANSI-colored single-account view output. | — |
| `golden/single_plain.bin` | Golden | Expected plain non-TTY single-account view output. | — |
| `golden/stale_color.bin` | Golden | Expected ANSI-colored matrix output with stale cache and failed accounts. | — |
| `golden/stale_plain.bin` | Golden | Expected plain matrix output with stale cache and failed accounts. | — |
| `mcp_stub.py` | Helper | Minimal stdio MCP server used to verify subprocess cleanup on `agy` exit. | — |
| `probe_results.py` | Helper | Canonical `AgyResult` fixtures for probe outcome and catalog tests. | — |
| `refresh_child.py` | Helper | Child helper for signal interruption tests during an unending quota probe. | — |
| `refresh_harness.py` | Helper | Shared setup for `refresh_stale` tests with scripted responses, fake Keychain, and temp cache. | — |
| `scenario.py` | Helper | Supervisor test harness pairing scripted fake `agy` runs with scripted account pickers. | — |
| `supervisor_harness.py` | Helper | Subprocess entrypoint running `Supervisor` on fake `agy` for OS signal tests. | — |
| `support.py` | Helper | Shared test doubles: in-memory/file Keychains, JWT token builders, app sign-in helpers, supervisor factories, and liveness checks. | — |
| `test_accounts.py` | Test | Isolated CLI file slot (`FileTokenSlot`), Keychain backup, token harvesting, roster, rotation pool, locks, and macOS Keychain validation tests. | — |
| `test_add_account.py` | Test | Account onboarding tests against isolated temporary `--gemini_dir` OAuth flows without locking/clearing live slots. | — |
| `test_app_login.py` | Test | `AppLoginSync` guards, the single-writer guard over `agylib`, and terminal-session switches (rotation, outside-rotation, no-account-left, pinned). | — |
| `test_argv.py` | Test | Supervised CLI eligibility filtering and `--conversation` / `--model` resume argument builders. | — |
| `test_backoff.py` | Test | Failure backoff curve timing, doubling caps, and failure counting. | — |
| `test_catalog.py` | Test | `ModelCatalog` parsing, per-account capability checks, failure backoff, and JSON persistence. | — |
| `test_cli_accounts.py` | Test | `agy-core accounts` snapshot schema and inventory aggregation. | — |
| `test_cli_auto.py` | Test | `agy-auto` entrypoint supervision routing, passthrough, and hook management commands. | — |
| `test_cli_core.py` | Test | In-process `agy-core` subcommand tests (including the `launch` terminal session) in isolated environments and Keychains. | — |
| `test_cli_quota.py` | Test | `agyq` CLI refresh, rendering, and exit behavior. | — |
| `test_cloud_oauth.py` | Test | OAuth client discovery and the refresh-token search across candidate clients, modeled on Google's measured answers: the issuing client at any position, revoked vs. unvouched logins, and how each ends as a probe status. | — |
| `test_cloud_identity.py` | Test | The `User-Agent` taken from the installed `agy` (version parsing, fallbacks, once per process, host naming) and a fake Cloud Code that serves only the Antigravity CLI: every probe request carries the identity, and a refused caller ends as an `error`, never a refused account. | — |
| `test_cloud_parse.py` | Test | Cloud Code v1internal response parsing: quota summaries, refusals (a refused client is an `error`, not an ineligible account), model lists, and HTTP error classification. | — |
| `test_cloud_probe.py` | Test | Direct HTTPS probing: loopback round trip with token refresh and rotation, 401 retry, and the Keep-Alive/curl transports. | — |
| `test_cloud_relay.py` | Test | `cloud_relay` passive metadata extraction, tier/region/tag/default-model caching, and the inventory fields built from them (including `recheck`). | — |
| `test_conversation_meta.py` | Test | Conversation ID, title, status, and error tracking from logs and summary databases. | — |
| `test_entrypoint.py` | Test | Verification of `bin/agy-core` behavior and Tauri bundling configuration. | — |
| `test_events.py` | Test | Stop event parsing, classification, and incremental reading. | — |
| `test_fakecloud.py` | Test | Local `fakecloud` proxy tests verifying simulated quota errors vs. forwarded requests. | — |
| `test_guard.py` | Test | `guard` hook notification throttling and non-blocking guarantees. | — |
| `test_hooks.py` | Test | Hook installation, inspection, removal, and shell wrapper scripts. | — |
| `test_journal.py` | Test | Rotation audit logging and best-effort macOS desktop notifications. | — |
| `test_keychain_real.py` | Test | Temporary credential store verification of `MacKeychain` (`security`) and `WinCredKeychain`, verifying `FileTokenSlot` never writes OS Keychain `gemini/antigravity`. | — |
| `test_launch.py` | Test | Session startup account selection, authentication confirmation, and slot restoration. | — |
| `test_package.py` | Test | Minimum Python version enforcement on `agylib` package import. | — |
| `test_probe.py` | Test | `query_usage` and `query_models` tests against scripted fake `agy` binaries. | — |
| `test_proctree.py` | Test | Live child process tree enumeration and termination cleanup. | — |
| `test_quota.py` | Test | Usage report parsing and serialized quota structures. | — |
| `test_quota_from_result.py` | Test | Mapping `agy /usage` probe exits and stderr messages to account health states. | — |
| `test_refresh.py` | Test | `refresh_stale` due filtering, concurrent lock-free probing, retries, backup sync, token harvesting, live slot isolation invariants, and one-time re-probing of outcomes cached by another version. | — |
| `test_refresh_models.py` | Test | Coordinated model catalog refresh scheduling and error isolation. | — |
| `test_refresh_process.py` | Test | Slot integrity guarantees when quota refresh is terminated mid-probe. | — |
| `test_render.py` | Test | Byte-for-byte CLI rendering verification against golden binaries. | — |
| `test_roster.py` | Test | Account roster and rotation pool file editing. | — |
| `test_selection.py` | Test | Handoff selection filtering by model capability, scoring, and ranking. | — |
| `test_selftest.py` | Test | `agy-auto --selftest` contract validation, sandbox setup, and verification markers. | — |
| `test_status.py` | Test | `agy-auto --status` detection of supervised (`agy-auto`, `agy-core launch`) vs. plain `agy` processes. | — |
| `test_supervisor.py` | Test | Supervisor switch decisions, exhaustion handling, fast-fail stops, and notifications. | — |
| `test_supervisor_anchor.py` | Test | Login anchoring, pinned quota handling, and live roster updates. | — |
| `test_supervisor_models.py` | Test | Model-constrained handoff routing to capable accounts only. | — |
| `test_supervisor_process.py` | Test | Process lock contention, signal teardown, resume failure handling, and real POSIX signals. | — |
| `test_usage_cache.py` | Test | Quota cache aging, due detection, stale views, atomic persistence, and the rule that nothing another cache version wrote is trusted. | — |
| `test_user_copy.py` | Test | Automated audit ensuring all user-facing strings stay clear and non-technical. | — |
| `tmpdir.py` | Helper | Shared `TestCase` base providing isolated per-test temporary directories. | — |
| `tui_harness.py` | Helper | PTY integration harness running supervised sessions against real `agy`. | — |

## Module Dependencies

- Depends on: [`agylib`](../agylib/_ARCH.md)
- Used by: None
- Notes: Tests also inspect `bin/agy-core` (entrypoint script) and `desktop/src-tauri/tauri.conf.json` (packaging config).
