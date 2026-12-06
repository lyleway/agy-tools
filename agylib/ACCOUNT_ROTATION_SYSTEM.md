# Account Rotation Design

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Module: [agylib](_ARCH.md) · Related Design: [MODEL_CATALOG_SYSTEM.md](MODEL_CATALOG_SYSTEM.md)

## Design Goals

- **Keep work flowing when quota runs out.** `agy` reads its login once at startup and cannot hot-swap credentials in-process. A parent supervisor (`Supervisor`, behind both desktop sessions and `agy-auto`) therefore monitors `agy`, stops the current child cleanly when quota is exhausted, writes another healthy account's backup into the isolated CLI file slot (`~/.gemini/antigravity-cli/antigravity-oauth-token`), and restarts `agy` on the same conversation ID (`--conversation=<id>`) with a continuation prompt.
- **Never silently switch pinned sessions.** Sessions pinned to a specific account only notify on exhaustion instead of bypassing the user's choice.
- **Never alter `agy`'s own behavior.** Hooks always respond `{}`; whenever signals are ambiguous in CLI `agy-auto`, treat the session as unsupervised so `agy` runs identically to stock CLI.
- **Tell the user when an `agy` update breaks automatic switching.** `agy` replaces itself without notice and the switching rests on what its Stop hook delivers, so a build that has not passed is checked beside the session. A build that passes is never mentioned; one that does not is reported once and looked at again at later starts.
- **Tell the user when a newer `agy` is out and there is something they can do about it.** A session keeps the `agy` it started with, and on Windows these tools switch `agy`'s self-update off, so a release can sit unused for days. The reminder comes once per version, only when the user can act (reopen the session, or update by hand), and never while `agy` is still about to install the release by itself.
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
    launch --> watch["watch_agy<br/>kept beside the session"]
    auto --> watch
    watch --> ver["BuildVerifier<br/>an agy build that has not passed: self-test in the background"]
    watch --> upd["UpdateNotifier<br/>a newer agy: one reminder, when the user can act"]
    sup --> agyp["AgyProcess (PTY)"]
    agyp -->|"Stop event"| hook["bin/agy-auto-hook"]
    hook -->|"AGY_AUTO_EVENTS file (truncated per spawn)"| tail["EventTail → classify"]
    tail --> sup
    sup -->|"Quota exhausted"| pick["selection.pick_account<br/>fresh quota report, else probe the candidate"]
    pick --> probe["refresh_stale → account_probe<br/>agy usage --json in the account's probe home"]
    agyp -->|"status line payloads"| live["LiveQuota<br/>status-line helper → quota cache"]
    sup --> store["AccountStore<br/>Isolated CLI file slot + backups + lock"]
    sup -->|"After an automatic switch"| applogin["AppLoginSync<br/>Guarded writer of the app login"]
    probe --> cache["UsageCache"]
    live --> cache
```

## Core Components

| Component | Location | Responsibility |
| --- | --- | --- |
| `AccountStore` / `FileTokenSlot` | [accounts.py](accounts.py), [token_slot.py](token_slot.py) | Isolated `0600` CLI file active slot, per-account Keychain backups, token harvesting, and cross-process slot lock |
| `AppLoginSync` | [app_login.py](app_login.py) | The only writer of the Antigravity app's login (Keychain `gemini/antigravity`); moves it along with an automatic switch under strict guards |
| `run_agy` / `query_usage` | [probe.py](probe.py) | Runs the official `agy usage --json` / `agy models` headless in a private gemini dir; takes the output as soon as the JSON is complete; intercepts a browser sign-in prompt |
| `ProbeHome` | [probe_home.py](probe_home.py) | One persistent private gemini dir per account (its own login copy, refreshed in place by `agy`), one holder at a time, no session slot |
| `probe_account` | [account_probe.py](account_probe.py) | One account asked inside its home: quota, then the model list when due; a login prompt is retried once |
| `LiveQuota` / `statusline` | [live_quota.py](live_quota.py), [statusline.py](statusline.py) | Routes a supervised `agy`'s status line through a helper and folds its payloads (account, plan, quota) into the cache |
| `AccountQuota` / `parse_usage` | [quota.py](quota.py) | Quota domain structures, the names of the four quota buckets, and the `agy usage --json` parser |
| `UsageCache` | [usage_cache.py](usage_cache.py) | Per-account probe history, tiered TTL freshness, and stale fallback |
| `retry_delay` | [backoff.py](backoff.py) | Exponential backoff shared by quota probing and model catalog fetching |
| `refresh_stale` | [refresh.py](refresh.py) | Probes stale quotas (and due model catalogs) through the official `agy`: single-flight, at most two at once, one retry pass, cancellable; `need_report` also asks again every account whose newest answer is not a quota report |
| `classify` / `EventTail` | [events.py](events.py) | Incremental reading and classification of Stop hook payloads |
| `hooks` | [hooks.py](hooks.py) | Installs and verifies `Stop` and `PreInvocation` hooks |
| `BuildVerifier` / `BuildRecord` / `check_build` | [build_verifier.py](build_verifier.py), [build_record.py](build_record.py), [selftest.py](selftest.py) | Judges an `agy` build beside the session until it passes: the installed `agy` runs twice against `fakecloud` in a throwaway sandbox, the verdict is kept per build, and only a failure is reported, once |
| `UpdateNotifier` / `NoticeRecord` / `latest_version` | [update_notice.py](update_notice.py), [agy_release.py](agy_release.py), [agy_watch.py](agy_watch.py), [state_file.py](state_file.py) | Looks beside the session, at start and hourly, for a newer `agy` (the newest version read with `curl` from the manifest `agy`'s own updater reads, the installed one from `agy --version`) and tells the user once per version, across sessions, when there is something to do: reopen the session, or update by hand |
| `Supervisor` | [supervisor.py](supervisor.py) | CLI `agy-auto` supervisor orchestrating PTY monitoring, handoff, resumption, circuit breaking, and the live-quota follower |
| `AgyProcess` | [agy_process.py](agy_process.py) | PTY subprocess spawning (event file, status line routed through the helper), graceful termination, and descendant reaping for CLI `agy-auto` |
| `pick_account` / `Need` | [selection.py](selection.py) | Selects the next account when quota is exhausted: ranks by last-known quota, asks again whatever is not a fresh quota report, and says so when it can only rely on an old one or cannot judge a candidate; when none has quota it hands back what each candidate showed (`Shortfall`) for the journal; abandons the wait as soon as the session is told to stop |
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
- **Limit**: the new login is guaranteed to be in the Keychain, not that the app is using it. An app that is already running did not pick it up within the 90 seconds watched (Antigravity 2.38, macOS). The next start runs as the new account, and the app then shows its own terms card ("One last thing before getting started…") once per account change, because it remembers only the last account that confirmed it. Nothing here answers that card.

### Quota Through the Official `agy` & Cache

Our code never presents an account's token to Google. Every request that reads quota comes from an `agy` process that Google's own client runs.

- **Idle accounts (probe)**: `refresh_stale` runs `agy --gemini_dir <probe home> usage --json` for each due account, via `account_probe.probe_account`. The probe home (`agy-probe/<hash of the address>`) is private to the account and persistent: it holds a copy of the account's login that `agy` refreshes in place, so later probes start with a valid access token, and the session slot (`antigravity-oauth-token`) and `slot.lock` are never touched. One process at a time may run in a home (`ProbeHome.exclusive`); a probe that waited for the home first checks whether another process already answered (`still_due`).
- **Bounds**: at most two `agy` processes run at once (each weighs ~170 MB), each with a 60 s timeout. The output is taken as soon as the JSON is complete and `agy` is stopped, so a probe normally ends within seconds. A browser sign-in prompt (the login no longer works) is intercepted by a stub, retried once, and then judged `auth_failed`. After the first pass, failures get one more pass (`_still_failing`). A `ProbeCancelledError` ends waiting probes at once when the session is told to stop.
- **Account in use (live)**: a supervised `agy` is started with `--settings` that replaces only its `statusLine` with the helper (`statusline.session_settings`): the helper stores each payload `agy` hands its status line and then runs the user's own status line command on the same bytes, so the display is unchanged (`padding` and `stack_with_default` of the user's line are kept; without a status line of the user's the helper prints nothing, stacked below `agy`'s built-in one). `LiveQuota` folds the stored payload into the cache every 10 s and once more before each new `agy` starts and when the session ends. Payload limits that are not listed stay unknown (as in `agy usage`), the plan name becomes the tier, and models already known are kept. Not available on Windows, nor with an `agy` whose `--help` does not list `--settings` (asked once per session, so an older `agy` is never started with a flag it would reject), where quota comes from probes only. A `--settings` the caller passes itself is left alone.
- **Selection**: `pick_account` orders the candidates by last-known family quota (`rank`: an account known to be refused goes last, never away), then asks them one at a time, best first. Only a fresh quota report stands as it is; every other answer, however recent (a failure inside its backoff, a refusal, no login), is asked again (`refresh_stale(need_report=True)`), because the network may have changed since. When that look fails too, the last good report stands in if it showed some quota (`Choice.confirmed` is False and the switch notice says it could not be confirmed); it does not after `auth_failed` (no old quota makes up for a lost login) nor when it showed nothing left (the window may have reset since). The first confirmed candidate with at least `MIN_GOOD_PCT` wins, else the best one with any quota. A candidate's quota is the smallest share in the buckets of the model's family that its report lists (all four for a model of no known family): a window the report leaves out says nothing, since a plan may have none of that kind (a weekly-only plan has no 5-hour window), while a family with no listed bucket counts as having no quota. With nothing usable and some candidate unjudged, `UnjudgedAccountsError` is raised, so "all short of quota" is only said when every candidate gave a fresh quota report showing none. Then `pick_account` returns a `Shortfall` whose `detail` lists what each candidate showed in every bucket of the model's family (`b@x.com: Gemini 每周 0%, Gemini 5小时 100%`; `无数据` where the report has no figure), and the supervisor's journal line carries it in brackets after the notice, which stays as short as before. After a give-up the supervisor ignores quota errors for `give_up_cooldown_seconds` (60 s).
- Cache TTL tiers (`usage_cache._lifetime`): `30m` for healthy/`no_keychain`/`unsupported_region` (a refused location follows the network, which the proxy exit can change), `24h` only for `ineligible` (the account's own refusal, which only the user can lift), exponential backoff (`60s` to `30m`) for transient failures. `force` and `need_report` ask again regardless. A live payload counts as a fresh answer for its account.
- Nothing a cache file written by another `CACHE_VERSION` says is trusted: every entry is probed once more (`Entry.legacy`, shown to the app as `quota.recheck`, its failure count dropped), whatever its TTL or backoff says, because a version change means probing learned to judge differently. Bump `CACHE_VERSION` whenever that happens.

### Hooks & Supervision Boundaries

- Terminal `agy-auto`: supervises only when ≥2 pool accounts exist, invocation is an interactive long-lived session, and the active account is not marked manual-only; anything uncertain passes directly to stock `agy`.
- Desktop app: sessions are launched through `agy-core launch` inside a PTY, controlled explicitly via `--account <email|auto>`, `--model`, `--cwd` and `--resume`; switching a session to another account reopens its conversation with another `launch --resume`.
- `hooks.install` registers `agy-auto` hooks in `~/.gemini/config/hooks.json`: `Stop` ([agy-auto-hook](../bin/agy-auto-hook)) appends events to `AGY_AUTO_EVENTS`, and `PreInvocation` ([agy-auto-guard](../bin/agy-auto-guard)) emits a one-time notice in unsupervised terminal sessions. Both always reply `{}`.

### Checking a New `agy` Build

`agy` updates itself, and an update that changed what the Stop hook delivers would stop the switching with nothing to tell the user. Every session start (`cli_sessions.launch` for the app, `cli_auto._launch` for `agy-auto`) therefore runs `watch_agy` around the supervisor, and `watch_agy` runs `verify_in_background` beside the reminder of the next section.

- **What is checked**: `selftest.check_build` runs the installed `agy` twice (`-p ping`, then `--conversation=<id>` with `继续`) against `fakecloud` in a throwaway `--gemini_dir` that has the Stop hook installed. It checks that the hook delivers the event, that the quota error is classified `QUOTA`, that the event carries the conversation id, the model name and a reset time, and that the conversation reopens by id. No quota is spent. The sandbox holds a `0600` copy of the login, `AGY_CLI_DISABLE_AUTO_UPDATE=true` keeps that `agy` from replacing itself mid-check, and the whole sandbox is deleted when the check ends, finished or cancelled.
- **Which build**: a build is the size and modification time of the `agy` executable (`build_record.identify`). `BuildRecord` (`build-record.json`) holds the verdict, `passed` or `failed`, for the latest judged build only. A build that passed is not checked again; one that failed is checked again at each start, so a fixed tool or `agy` is noticed. The build is read before the run, and the verdict counts only if it is the same one afterwards.
- **Beside the session**: the check runs on a daemon thread that starts with the session, so the session neither waits for it nor hears of it, and nothing it raises reaches the `agy` screen. Ending the session cancels it: the runner kills the sandbox `agy` and its children. One process at a time checks (`build-record.lock`, taken without waiting: a session that finds it held stands aside), and the record is read again inside the lock, since another session may have judged the build meanwhile.
- **What the user hears**: a pass is a journal line and nothing else. A first failure is tried once more after 3 s, so a busy machine is not blamed on the build. A second failure first saves `failed`, then journals the failed checks and sends one desktop notification (in the app's name from `agy-core launch`, as `agy-auto` from the terminal); saving first means a verdict that cannot be kept is journaled but never reported again at every start. The notification says nothing technical (`test_user_copy.py` audits it). A build that failed already is looked at once at each later start, without a retry: still failing is a journal line, and a pass is saved (`passed`) and journaled as recovered, with no notification.
- **No verdict**: a hook can only be judged once `agy` has made the model call, and `agy` checks its account with Google first, so a run that stops short of that call (no network, a proxy that is down, a login that no longer works) says nothing about the build. The same holds when there is no `agy`, hook script or login, when `agy` asks to sign in again, when the check is cancelled or the sandbox cannot be made, and when the build is replaced while the check runs. Nothing is recorded and nobody is notified; the journal keeps one line with the reason (none for a cancelled check), and the next session start asks again.
- **By hand**: `agy-auto --selftest` runs the same check in the foreground, prints each item, and records the verdict.
- **Limits**: the server is canned, so the check proves what the installed build does with the hook, not that Google has switched hooks on for the account. On Windows only the unit tests have run the check, against a scripted `agy`.

### Telling the User About a Newer `agy`

A running session never changes build: it keeps the `agy` it started with. `agy` starts an updater in the background whenever it runs (at most every 15 minutes, and the quota probes run `agy` too), so on macOS a release usually reaches the disk soon after it is out, and only a session opened after that uses it. Where `agy` is started with `AGY_CLI_DISABLE_AUTO_UPDATE=true`, which these tools do on Windows unless the user set it, a release is never installed unless the user updates by hand. `watch_agy` therefore also runs `notify_updates_in_background` around the supervisor, beside the build check.

- **Newest version**: `latest_version` reads the manifest `agy`'s own updater reads (a small JSON file per platform and architecture whose `version` is the build `agy` would install), so what is announced is what `agy` would install. The request goes through the system `curl` (`_platform.curl_binary`: `/usr/bin/curl`, or `curl.exe` from `System32` on Windows), which follows the user's proxy settings, socks ones included, refuses a redirect to anything but https and gives up after 10 s or a body over 64 KB. The address was taken from the `agy` binary and is not published. If it changes, or the manifest changes shape, the newest version is unknown and no notice comes; the journal says so once per session.
- **Version of the session and of the disk**: `installed_version` runs `agy --version` with `AGY_CLI_DISABLE_AUTO_UPDATE=true`, so asking never starts an update. The version a session runs is read once as it starts, between two readings of the build (`build_record.identify`); if the file was replaced meanwhile, the session is not watched and the journal says so.
- **When the user hears of it**: the thread looks at start and then every hour. A look does nothing unless the newest version is newer than the session's and has not been announced. Then, from what is installed now and whether `agy` updates itself (`auto_update_enabled`; only an explicit off counts as on, so a setting it does not understand never promises an update nobody will do):
  - installed already (at least as new as the newest): "reopen the session";
  - not installed and `agy` will not update itself: "run `agy update`, then reopen the session";
  - not installed but `agy` updates itself: nothing, the next look asks again. A notice now would be daily noise for something that needs no action, and it comes as soon as the update lands.
- **Once per version, across sessions**: `NoticeRecord` (`update-notice.json`) holds the newest version announced, and a version that is not newer is never announced again. A look takes `update-notice.lock` without waiting (a session that finds it held stands aside until its next look) and reads the record again inside the lock. The record is saved before the notification is sent, so a record that cannot be written ends this session's watch (one journal line) instead of repeating the notice at every look. The notification says nothing technical (`test_user_copy.py` audits it); the three versions go to the journal.
- **Beside the session**: the thread is a daemon the session neither waits for nor hears of; nothing it raises reaches the `agy` screen (it becomes a journal line). Ending the session stops the wait and drops a look still under way.
- **Limits**: a session the supervisor reopens on another account starts the `agy` that is on disk then, so the reminder can still say "reopen" to a session that already runs the newest build. On Windows only the unit tests have run the version commands and the `curl.exe` lookup, against a scripted `agy` and a local stand-in for the manifest server.

## References

- Tests: [test_app_login.py](../tests/test_app_login.py), [test_live_quota.py](../tests/test_live_quota.py), [test_statusline.py](../tests/test_statusline.py), [test_supervisor_live.py](../tests/test_supervisor_live.py), [test_account_probe.py](../tests/test_account_probe.py), [test_probe_home.py](../tests/test_probe_home.py), [test_supervisor.py](../tests/test_supervisor.py), [test_supervisor_anchor.py](../tests/test_supervisor_anchor.py), [test_supervisor_process.py](../tests/test_supervisor_process.py), [test_selection.py](../tests/test_selection.py), [test_selection_need.py](../tests/test_selection_need.py), [test_events.py](../tests/test_events.py), [test_usage_cache.py](../tests/test_usage_cache.py), [test_refresh.py](../tests/test_refresh.py), [test_launch.py](../tests/test_launch.py), [test_hooks.py](../tests/test_hooks.py), [test_build_record.py](../tests/test_build_record.py), [test_build_verifier.py](../tests/test_build_verifier.py), [test_selftest.py](../tests/test_selftest.py), [test_agy_release.py](../tests/test_agy_release.py), [test_update_notice.py](../tests/test_update_notice.py), [test_update_notice_session.py](../tests/test_update_notice_session.py), [test_agy_watch.py](../tests/test_agy_watch.py), [test_state_file.py](../tests/test_state_file.py), [test_curl_binary.py](../tests/test_curl_binary.py).
- Real-CLI manual verification: [e2e_tui.py](../tests/e2e_tui.py), [e2e_guard.py](../tests/e2e_guard.py).
- Bug log (what broke in which build, what each fix solved or missed, lessons): [ACCOUNT_ROTATION_20261204_20261210_BUGFIX_LOG.md](ACCOUNT_ROTATION_20261204_20261210_BUGFIX_LOG.md).
