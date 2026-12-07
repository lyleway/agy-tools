# tests — Python Test Suite

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

`unittest` suite covering unit and process-level behavior of `agylib`, scripted fake-`agy` supervisor scenarios, and golden output comparisons against real CLI fixtures.
`tests/__init__.py` ensures automated tests never invoke real `agy`; manual scripts verifying real `agy` (`e2e_*.py`) stay separate.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `__init__.py` | Helper | Package guard pointing `probe.AGY_BIN` and the probe homes' installation id at a nonexistent path, so a probe a test forgot to fake fails loudly instead of running the real `agy`. | — |
| `core_command.py` | Helper | Isolated temporary filesystem (including the app's language-server announcement folder, automatic-switching setting and lock), Keychain and scripted Antigravity app test harness shared by `agy-core` CLI tests. | — |
| `e2e_guard.py` | Manual | End-to-end check for the `guard` hook against real `agy`: `python -m tests.e2e_guard`. | — |
| `e2e_tui.py` | Manual | End-to-end PTY check for `agy-auto` against real `agy`: `python -m tests.e2e_tui`. | — |
| `fake_agy.py` | Helper | Scripted fake `agy` process used by supervisor, launch and self-test tests; records each launch (arguments, folder, and the environment variables the code under test sets), can make the model call against `CLOUD_CODE_URL` or stop with a message, can also run the `--settings` status line command on a scripted payload at start-up and again at scripted times, as `agy` does when it redraws, and answers `--help` with the flag list. | — |
| `fake_language_server.py` | Helper | The Antigravity app's language server as a local HTTP server in the real server's shape (token, service path, a zero left out of a model's quota, the account changing only once asked to read the login again), plus its announcement file, so no test touches the real app. | — |
| `fake_usage_agy.py` | Helper | Scripted fake `agy` for quota/model probing tests controlled via `FAKE_USAGE_MODE`; records how it was started (arguments, folder, and the environment variables the probe sets). | — |
| `fake_version_agy.py` | Helper | Scripted stand-in for `agy --version` controlled via `FAKE_VERSION_MODE` (print, fail, hang); records how it was started (arguments and the self-update switch). | — |
| `fixtures/agy_models_gemini4.txt` | Fixture | Sample `agy models` output for an account with Gemini 4 access. | — |
| `fixtures/agy_models_standard.txt` | Fixture | Sample `agy models` output for a standard account without Gemini 4 Neon/Carbon. | — |
| `fixtures/matrix_quotas.json` | Fixture | Sample multi-account input for matrix view rendering tests. | — |
| `fixtures/status_payload.json` | Fixture | A real status-line payload `agy` hands its status line (account, plan, four quota windows), with local paths and the address neutralised. | — |
| `fixtures/stop_quota_payload.json` | Fixture | Sample `Stop` hook JSON payload emitted when `agy` exhausts quota. | — |
| `fixtures/stop_third_party_payload.json` | Fixture | The `Stop` hook JSON payload of a real session that ran into the limit the Claude and GPT models share (error text and reset hint as `agy` worded them), with local paths and the conversation id neutralised. | — |
| `fixtures/usage.json` | Fixture | Single-account usage report fixture matching `agy usage --json`. | — |
| `fixtures/usage_gemini4.json` | Fixture | Sample `agy usage --json` output for a Gemini 4-capable account. | — |
| `fixtures/usage_real.json` | Fixture | Captured real-account `agy usage --json` output. | — |
| `fixtures/usage_weekly_only.json` | Fixture | Captured real `agy usage --json` output of a plan with one limit only (Gemini weekly; no 5-hour window, no Claude/GPT group), with nothing that names the account. | — |
| `golden/matrix_color.bin` | Golden | Expected ANSI-colored matrix view terminal output. | — |
| `golden/matrix_plain.bin` | Golden | Expected plain non-TTY matrix view output. | — |
| `golden/single_color.bin` | Golden | Expected ANSI-colored single-account view output. | — |
| `golden/single_plain.bin` | Golden | Expected plain non-TTY single-account view output. | — |
| `golden/stale_color.bin` | Golden | Expected ANSI-colored matrix output with stale cache and failed accounts. | — |
| `golden/stale_plain.bin` | Golden | Expected plain matrix output with stale cache and failed accounts. | — |
| `mcp_stub.py` | Helper | Minimal stdio MCP server used to verify subprocess cleanup on `agy` exit. | — |
| `notice_harness.py` | Helper | The stand-in world of the newer-`agy` reminder tests: versions and builds the stand-ins report (changeable between looks), a journal that collects notifications, the notice record and its lock in a temporary folder, and a notifier built on them. | — |
| `probe_results.py` | Helper | Canonical `AgyResult` fixtures for probe outcome and catalog tests. | — |
| `refresh_child.py` | Helper | Child helper for signal interruption tests during an unending quota probe. | — |
| `refresh_harness.py` | Helper | Shared setup for `refresh_stale` tests with scripted probe outcomes, fake Keychain, temp cache and probe homes. | — |
| `scenario.py` | Helper | Supervisor test harness pairing scripted fake `agy` runs with scripted, cancellable account pickers (and, optionally, a live-quota follower and the quota ledger), plus the quota-error events and status payloads those runs hand out. | — |
| `summaries_db.py` | Helper | A conversation summaries database as agy keeps it (create it, add or change a summary) for the tests of the summary reader and of a supervised session's status. | — |
| `supervisor_harness.py` | Helper | Subprocess entrypoint running `Supervisor` on fake `agy` for OS signal tests. | — |
| `support.py` | Helper | Shared test doubles: in-memory/file Keychains, JWT token builders, app sign-in helpers, a scripted Antigravity app (installed or not, its process ids, so no test touches the real one), supervisor factories, and liveness checks. | — |
| `test_account_probe.py` | Test | `probe_account` / `usage_of`: one account asked inside its own prepared home under its lock, a login prompt retried once, the model list fetched only when due and the quota is ok, a saved answer ending a waiting probe, cancellation. | — |
| `test_accounts.py` | Test | Isolated CLI file slot (`FileTokenSlot`), Keychain backup, token harvesting, roster, locks, and macOS Keychain validation tests. | — |
| `test_add_account.py` | Test | Account onboarding tests against isolated temporary `--gemini_dir` OAuth flows without locking/clearing live slots. | — |
| `test_agy_release.py` | Test | What is known about `agy`'s releases: version numbers read and compared as numbers, the installed version asked without starting `agy`'s update (a failing, hanging or missing `agy` is unknown), who updates `agy` (only an explicit off counts), which manifest suits a machine, and the newest version read through real `curl` from a local stand-in server (a missing, failing, malformed, oversized, redirected or unreachable manifest is unknown). | — |
| `test_agy_watch.py` | Test | `watch_agy`: both watches run beside the block in order and end with it, even when it fails, defaults to the files the tools keep, and a file left as none is handed on. | — |
| `test_antigravity_app.py` | Test | The macOS backend of the app's process control against a fake `ps`/`kill`/`open`/`osascript`: its processes (and their ids) are those running from inside its bundle (found wherever it is installed, others never), whether it is installed (the usual folder, else the system's registry, a failed lookup never read as an absence), the main process asked once and alone while it is there, what it leaves behind asked once it has gone, nothing ever forced, a listing that fails is never read as the app being gone, `open` goes through the app's identifier; plus real stand-in processes: the whole bundle ends and nothing else, one that ignores the request is left running. | — |
| `test_app_auto.py` | Test | `AppAutoSwitch` against the fake language server: nothing happens without a group, with a group of one, with the app closed, for an account outside the group or with quota left; a used-up account is moved in place to the candidate picked for every model and the app is then left alone for five minutes, nobody able to take over (too little quota, other models, candidates that cannot be judged, no saved login) is reported once, and an app that cannot be moved in place is never quit. | — |
| `test_app_auto_setting.py` | Test | The app's automatic-switching group: none to begin with, stored and read back spelled as the existing group, a name without a group refused and nothing changed, a blank name clears it, an unreadable file means none, a failed save reported in plain words. | — |
| `test_app_engine.py` | Test | `AppEngine` / `AppLink` against the fake language server: the server is found only through the announcement of a live part of the running app (stale, foreign, unlistable and malformed ones ignored, the newest live one wins); the account served, the least quota left (zero left out by the server counts as zero, unknown as unknown) and the quota windows are read; the server follows the login only once asked to; every request carries the token, stays on the machine whatever proxy is set, and every failure is a plain-worded error with its cause apart. | — |
| `test_app_login.py` | Test | `AppLogin`: which account the app is signed in as (signed out is none, a damaged login is reported), the login exactly as stored (so it can be put back), a saved login handed over only while the login it replaces is still there, a write that did not stick reported and not retried; the single-writer guard over `agylib` and the guard that only switching the app itself (not the CLI's automatic switching) can reach the login. | — |
| `test_app_switch.py` | Test | `AppSwitch`: a closed app is switched and left closed, a running one is moved in place without being quit (and without needing the user's agreement), a server that does not follow leaves the app on its old login (put back, never over a login made meanwhile) and one that cannot be reached changes nothing, either falling back to the quit-and-reopen path once the user agreed, a running one is not quit without the user's agreement and is then quit, switched and reopened, an app that will not leave keeps its account, a login made meanwhile is not overwritten, a failed write still reopens the app, and every refusal happens before anything is quit. | — |
| `test_argv.py` | Test | Supervised CLI eligibility filtering and `--conversation` / `--model` resume argument builders. | — |
| `test_backoff.py` | Test | Failure backoff curve timing, doubling caps, and failure counting. | — |
| `test_build_record.py` | Test | The build record: how a build is told apart, one verdict for the latest build only, a damaged or foreign record read as none, atomic writes that leave nothing behind. | — |
| `test_build_verifier.py` | Test | The background build check: a pass recorded and left alone, a failure reported once and looked at again at later starts, a first failure retried once, no verdict when nothing could be judged, one checker at a time across sessions, abandoned when the session ends, never an exception out of the thread. | — |
| `test_catalog.py` | Test | `ModelCatalog` parsing, per-account capability checks, failure backoff, and JSON persistence. | — |
| `test_cli_accounts.py` | Test | `agy-core accounts` snapshot schema (each account's rotation group) and inventory aggregation. | — |
| `test_cli_app.py` | Test | `agy-core app-switch`, `app-auto-group`, `app-auto` and the `app_email` / `app_auto_group` of the account list: the agreement to quit is a flag, a switch takes turns with the automatic check, failures are worded for the user and journal their cause, a login left by an uninstalled app is left out, only an existing group can be chosen (and the CLI's groups stay as they are), the check looks once a round, passes on what it finds, goes on after a failed look and never runs twice at once, it reads the group, its members and the models afresh at every look, and nothing is offered where the platform cannot control the app. | — |
| `test_cli_auto.py` | Test | `agy-auto` entrypoint supervision routing, passthrough, hook management commands, the watch (build check, newer-`agy` reminder) wrapped around a supervised session, and the quota errors of that session reaching the quota cache. | — |
| `test_cli_core.py` | Test | In-process `agy-core` subcommand tests (the `group` command with its name rules, an account leaving its group when removed, health, refresh and add-account) in isolated environments and Keychains. | — |
| `test_cli_launch.py` | Test | In-process `agy-core launch`, the terminal session: an automatic session starting inside its group or refused for a group too small to rotate, agy started in full screen mode unless the user's settings hold a mode, the watch beside it, and a limit the session runs into reaching the quota cache the app reads. | — |
| `test_cli_quota.py` | Test | `agyq` CLI refresh, rendering, and exit behavior. | — |
| `test_conversation_meta.py` | Test | Conversation ID, title, status, and error tracking from logs and summary databases. | — |
| `test_curl_binary.py` | Test | The `curl` that fetches the release manifest: the system's own on POSIX whatever the search path holds, the one in `System32` on Windows when it is there and a search-path lookup when it is not. | — |
| `test_entrypoint.py` | Test | Verification of `bin/agy-core` behavior and Tauri bundling configuration. | — |
| `test_events.py` | Test | Stop event parsing, classification (the account's own limit, the limit the Claude and GPT models share, an unrecognised wording), the reset time an error names, and incremental reading. | — |
| `test_exhaustion.py` | Test | A quota error taken into the quota cache: which window it says ran out and until when (the family from the model or the error, the 5-hour window from the weekly one by the time left, nothing for a countdown no window has), written as 0% with the rest of the last known quota kept, listed accounts only, and the user told once per window of a limit switching cannot help. | — |
| `test_fakecloud.py` | Test | Loopback `fakecloud` tests: the model call gets the quota error and is counted, everything else is canned, nothing is forwarded, and a client that hangs up mid-request leaves stderr clean. | — |
| `test_guard.py` | Test | `guard` hook notification throttling and non-blocking guarantees. | — |
| `test_hooks.py` | Test | Hook installation, inspection, removal, and shell wrapper scripts. | — |
| `test_install_script.py` | Test | `install.sh --build` run against stub `pnpm` and `cargo` that fail on real work, so the real installed app is never reached: a pnpm older than 9 is refused before anything is built, pnpm 9 and newer go on to install the dependencies. | — |
| `test_journal.py` | Test | Rotation audit logging and best-effort macOS desktop notifications. | — |
| `test_keychain_real.py` | Test | Temporary credential store verification of `MacKeychain` (`security`) and `WinCredKeychain`, verifying `FileTokenSlot` never writes OS Keychain `gemini/antigravity`. | — |
| `test_launch.py` | Test | Session startup account selection (a pinned account, or the best member of an `auto:<group>` rotation group), authentication confirmation, and slot restoration. | — |
| `test_package.py` | Test | Minimum Python version enforcement on `agylib` package import. | — |
| `test_live_quota.py` | Test | Status payload → account, plan and quota (limits it does not list stay unknown), folded into the cache only when listed and newer, with plan and models kept; the follower thread, final sync and cleanup; argument wrapping, including the full screen default. | — |
| `test_live_quota_stale.py` | Test | A status line that lags behind never undoes a window the cache knows ran out: an unused or fuller report of the same window is older news, another window or one past its end is taken as it is, across repeated payloads, and a fold that began before the ledger wrote is not saved over what it wrote. | — |
| `test_probe.py` | Test | `query_usage` and `query_models` tests against scripted fake `agy` binaries, the environment and folder a caller may set for `run_agy`, and a whole report that stays a success when the system refuses the kill that follows it. | — |
| `test_probe_home.py` | Test | `ProbeHome`: private login copy and shared installation id, a login agy refreshed kept while a new sign-in replaces it, folder naming, mutual exclusion, discard and cancellation. | — |
| `test_proctree.py` | Test | Live child process tree enumeration and termination cleanup. | — |
| `test_pty_spawn.py` | Test | `spawn_pty`: a signal that reaches the child right after the fork ends it, instead of running the caller's handler on a copy of the caller's stack, and the caller's signals stay unblocked (run in a fresh interpreter, so that no forked copy of the test runner can carry on running tests). | — |
| `test_quota.py` | Test | Usage report parsing, serialized quota structures, bucket names, and the moment a reset text names. | — |
| `test_quota_from_result.py` | Test | Mapping `agy usage` probe exits and stderr messages to account health states. | — |
| `test_refresh.py` | Test | `refresh_stale` due filtering, bounded concurrency, single-flight, the retry pass, cancellation, live slot isolation invariants, and one-time re-probing of outcomes cached by another version. | — |
| `test_refresh_models.py` | Test | Coordinated model catalog refresh scheduling and error isolation. | — |
| `test_refresh_process.py` | Test | Slot integrity guarantees when quota refresh is terminated mid-probe. | — |
| `test_render.py` | Test | Byte-for-byte CLI rendering verification against golden binaries. | — |
| `test_rendering.py` | Test | `default_rendering`: full screen unless the user's settings hold a rendering mode (any value, a file with a byte order mark, a file that is no settings object). | — |
| `test_roster.py` | Test | Account roster file editing, and an account leaving its rotation group when removed. | — |
| `test_rotation_groups.py` | Test | Rotation groups: the stored `{e-mail: group}`, name rules (whitespace, length, case-insensitive adoption of an existing group), peers of an account, forgetting, edits made at once all landing, a directory that cannot be written, a damaged file, and the one-time takeover of the retired manual-only list, also when several readers start together. | — |
| `test_selection.py` | Test | Handoff selection by quota: scoring (a bucket the report lacks is left out, so a weekly-only plan is judged by its weekly window), ranking, asking again whatever is not a fresh quota report, the last-good fallback (only one that showed some quota), candidates that cannot be judged, and what each candidate showed when none has quota. | — |
| `test_selection_need.py` | Test | What a session needs from the account it moves to: the quota family of its model, whether the model is held, which accounts are capable, and the shortage notice for an account in no group, alone in its group, or short of capable or funded peers. | — |
| `test_selftest.py` | Test | The hook contract check against a scripted fake `agy`: sandbox setup, both runs, what each failure looks like, the cases that judge nothing (no login, a sign-in prompt, an `agy` that stops before the model call, a replaced `agy`, an unusable sandbox), cancellation, nothing left behind, and `agy-auto --selftest`. | — |
| `test_state_file.py` | Test | The shared state-file helpers: an object read back or none for a missing, damaged or foreign file, replacement that never leaves a half-written file or a stray one, the non-blocking lock that turns a second taker away until the holder is done or has failed, and the same lock waited for up to a limit. | — |
| `test_status.py` | Test | `agy-auto --status` detection of supervised (`agy-auto`, `agy-core launch`) vs. plain `agy` processes, and the rotation groups it lists. | — |
| `test_supervisor.py` | Test | Supervisor switch decisions (an automatic switch leaves the Antigravity app's login alone), exhaustion handling (the journal keeps what each candidate showed, the notice stays short), fast-fail stops, and notifications. | — |
| `test_statusline.py` | Test | The status-line helper script (publishing, the user's command, exit status, privacy) and the `--settings` entry built around the user's own status line. | — |
| `test_supervisor_anchor.py` | Test | Login anchoring, pinned quota handling, and group-bound rotation: live group updates, no spill into other groups, staying put when alone in a group. | — |
| `test_supervisor_background_busy.py` | Test | A supervised session stays busy while a background task is not fully idle or a detached script runs after the summaries database clears. | — |
| `test_supervisor_exhaustion.py` | Test | A supervised session meets a quota error against the fake `agy`: the quota cache learns of the window before the session's state changes, a Claude / GPT limit is told and never switched away from (pinned or not, with or without a status file), the state clears with a turn that goes through while the fact stays, and a status line redrawn afterwards does not undo it. | — |
| `test_supervisor_live.py` | Test | A supervised session's status line runs through the helper against the fake `agy`: the quota reaches the cache, the user's own line still shows, every agy after a switch reports too. | — |
| `test_supervisor_messages.py` | Test | The notices the supervisor words when quota runs out: the time left as a countdown in whole minutes, the switch notice with its confirmed or unconfirmed remaining quota, the pinned notice, and the Claude / GPT notice that points to Gemini. | — |
| `test_supervisor_meta_sync.py` | Test | A supervised session's status follows its conversation: a stale running status without a live turn is ignored, a live turn shows busy, transient database errors keep the last answer, and connection problems are written and cleared from stop events. | — |
| `test_supervisor_models.py` | Test | Model-constrained handoff routing to capable accounts only. | — |
| `test_supervisor_process.py` | Test | Process lock contention, signal teardown (each signal is sent once agy is up or the probe has started, never after a fixed delay), resume failure handling, and real POSIX signals. | — |
| `test_update_notice.py` | Test | The newer-`agy` reminder, one look at a time: the three situations (installed already: reopen; not installed and not self-updating: update by hand; not installed but self-updating: wait), nothing when a version cannot be read, one notice per version across sessions, remembered before shown, one session at a time. | — |
| `test_update_notice_session.py` | Test | The reminder's thread: nothing started without an `agy` to watch, the version a session starts with read once (and not trusted when the file was replaced meanwhile), looks repeated until the session ends, the wait ended with it, never an exception out of the thread, and the watch context that starts and ends it. | — |
| `test_usage_cache.py` | Test | Quota cache aging (a lifetime per outcome), due detection (including callers that can act only on a quota report), stale views, atomic persistence, noting that one window ran out (the rest of the last known quota kept, nothing amended without a known quota), and the rule that nothing another cache version wrote is trusted. | — |
| `test_user_copy.py` | Test | Automated audit ensuring all user-facing strings (errors, give-up reasons, banners, desktop alerts) stay clear, non-technical and in Chinese. | — |
| `test_versions.py` | Test | The version check behind releases: every file declaring the product version agrees, a matching release tag passes, and a wrong tag or a drifted file is rejected. | — |
| `tmpdir.py` | Helper | Shared `TestCase` base providing isolated per-test temporary directories. | — |
| `tui_harness.py` | Helper | PTY integration harness running supervised sessions (status line routed through the helper) against real `agy`. | — |

## Module Dependencies

- Depends on: [`agylib`](../agylib/_ARCH.md), [`agylib/_platform`](../agylib/_platform/_ARCH.md), [`scripts`](../scripts/_ARCH.md)
- Used by: None
- Notes: Tests also inspect `bin/agy-core` (entrypoint script) and `desktop/src-tauri/tauri.conf.json` (packaging config), and run `scripts/check_versions.py` against the repository's version declarations.
