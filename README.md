# Agy 管家 (agy-tools)

English | [简体中文](README.zh-CN.md)

Multi-account manager and quota monitor for the official Antigravity CLI (`agy`), for macOS and Windows.

Sessions run your installed `agy` itself, so your settings, MCP servers, skills, rules and history all apply.

## Highlights

- **Runs your own `agy`**: every session is the official CLI itself; quota reads, model lists and weekly warmup turns go through `agy`, and Agy 管家 never sends your tokens to Google itself.
- **Unattended quota rotation**: named groups switch across accounts and model families when quota runs out, ordered by weight, earliest weekly reset and remaining quota; expiring weekly quota is used before it resets, all-dry groups wait for the earliest reset, and unused weekly windows are warmed so their countdown starts, with per-family warmup status shown.
- **Everything in one collapsible workspace**: a three-column desktop with session list, live terminal and quota column side by side, accurate model-reported context and quota indicators, custom session names, recent-activity times, new sessions on top, one-click account locating, real session deletion, per-account usage and experimental quota estimates, subscription renewal reminders, and a menu bar tray.
- **Context you can trust**: context usage comes from the tokens the model reported for its last request (never a local tokenizer estimate); the recommended 70% auto-compaction threshold (about 73.4万 on a 1M model) keeps long sessions from forgetting context early and avoids agy's high-context prompt-cache loss, and Terminal Settings compares both choices with the known-issue warning.
- **Usage and cost insight** (macOS): `/stats` and the in-app usage panel break down requests, tokens, cache hits, wait, speed and estimated cost by day, model and account; experimental token-quota estimates and weekly warmup countdowns round out the picture.
- **Terminal and desktop, one setup**: full official CLI capabilities in the terminal (`/voice` dictation and live voice, image/video/file paste and drag-drop, OSC 52 clipboard copy, OSC 9 notifications, `Ctrl+G` editor, search and links), HUD and terminal title, `agy-auto --monitor`, proxy without TUN, and one-click terminal setup.
- **Safe by design**: isolated CLI and Antigravity app logins, encrypted OS keychain backups, manifest-verified updates, safe migration from another status-bar tool, and automatic resume of running sessions after a quit or restart.

## Preview

Screenshots show the app's simulated demo data, not a real account.

![Three-column workspace with a live agy session, recent-activity times and warmup status badges in the quota column](assets/preview-session.png)

![Custom session name edited inline in the session header and session list](assets/preview-rename.png)

![Context usage details from the session header: share of the auto-compaction line and of the model window, from model-reported tokens](assets/preview-context.png)

![Usage statistics panel with per-account token usage and an experimental quota-estimate card](assets/preview-usage.png)

![New session: auto-rotation or a specific account, or continue a recent conversation](assets/preview-new-session.png)

![Account management: quotas, weekly-reset sorting, warmup status badges, rotation groups, weights, aliases, subscription details and Antigravity auto-switch](assets/preview-accounts.png)

![Subscription and payment details with the renewal reminder on an account card](assets/preview-subscription.png)

![Terminal settings: terminal commands, auto-compaction threshold comparison with the known 80%/90% issue, and session display switches](assets/preview-terminal.png)

![In-app update banner: update now, release notes, or later](assets/preview-update.png)

![Quit confirmation: choose which running sessions reopen automatically at the next launch](assets/preview-resume.png)

![Migration preview: accounts, settings and wiring to bring over from another status-bar tool](assets/preview-migration.png)

![macOS menu bar tray with the renewal reminder and warmup status badges](assets/preview-tray.png)

## Install

### macOS

Requires macOS 12+, Python 3.10+ and the official `agy` CLI (`~/.local/bin/agy`).

```bash
curl -fsSL https://raw.githubusercontent.com/lyleway/agy-tools/main/install.sh | bash
```

Downloads the prebuilt **Agy 管家.app** (Apple Silicon and Intel) from [GitHub Releases](https://github.com/lyleway/agy-tools/releases/latest) into `/Applications`.

### Windows

Requires Windows 10/11 and the official `agy` CLI (`%LOCALAPPDATA%\agy\bin\agy.exe`).

```powershell
powershell -NoProfile -Command "irm https://raw.githubusercontent.com/lyleway/agy-tools/main/install.ps1 | iex"
```

Downloads the prebuilt setup (x64) from [GitHub Releases](https://github.com/lyleway/agy-tools/releases/latest) and installs it for the current user; no separate Python needed. To build it from source instead (needs `pnpm`, `cargo` and `cargo-tauri`), run this from the repo root:

```powershell
.\install.ps1 -Build
```

## Features

Features marked `(macOS)` are available on macOS only; everything else works on both macOS and Windows.

- **One account per session**: pick one or let a rotation group take turns, with each account's plan and quota in view.
- **Start or continue a conversation**: New Session starts fresh on an account or rotation group, or opens the "继续历史对话" tab to pick (and, past five entries, search) a recent conversation under the chosen account; an ended session can also be reopened on another account from its account chip.
- **Rotation groups**: name the groups yourself (say Pro and Free, whose models differ) and put each account in one from account management. A session only rotates inside its group; an account in no group is never rotated.
- **Automatic switch when quota runs out** (auto-rotation sessions): the session reopens the same conversation on the next account of its group that supports its model and sends `继续` ("continue") to pick up. If the current model family has no usable quota, it falls back to the other family with a mapped model (`gemini-4-neon-xhigh` for Gemini, `claude-sonnet-5-5-high` for Claude Sonnet 5.5, or a listed same-family fallback) and updates the session's model; any positive other-family remainder is used before it would be wasted. When every account and family is out of usable quota, an automatic session stays `exhausted` showing a countdown and retries at the earliest 5-hour/weekly reset (or backs off when no reset time is known) while agy stays alive. A session pinned to one account stops and tells you instead.
- **Use expiring weekly quota** (auto-rotation sessions): when a group-mate's weekly window for either family resets within 6 hours and earlier than the corresponding current window, the session waits until it has been idle for 30 seconds with no running turn, subagent or pending question, then moves there, reopens the same conversation and sends `继续` so the soon-to-be-refreshed quota is used instead of overwritten. Targets with any quota left are drained, including small remainders and the other family with its mapped model; a freshly confirmed remainder is used before it resets rather than skipped. Targets follow the same ranking as automatic switching: account weight, earliest weekly reset, then remaining quota. Pinned sessions and sessions that are working are never moved; each move is recorded in the journal and followed by a cooldown.
- **Switch mid-session** from the account chip in the session header: a running session switches to the account you pick in place (same terminal and conversation), without reopening it.
- **Quota at a glance**: the quota column on the right shows 5-hour and weekly limits for Gemini and Claude/GPT, with reset countdowns. Account lists (the quota column, account management, pickers and tray menu) can be ordered with accounts that still have quota in more model families first, or by nearest weekly reset, with the "按周限" button in the quota column (the "按周限排序" toggle in account management); the choice is remembered and followed everywhere. Clicking an account in the quota column opens Account Management scrolled to that account's card and highlights it briefly; the general "管理" button opens it at the top.
- **Weekly countdown warmup**: when an account's Gemini or Claude weekly quota is still unused (100% left with no reset time, or its reset has already passed), a quota refresh sends one minimal `agy` request for that family so its weekly countdown starts, using the preferred model when that account lists it or another listed model of the same family. An unknown model list, or one with no model of that family, waits for a later refresh. As soon as the app learns that a family is waiting to be warmed, it refreshes at once, even with a fresh cache and the window in the background. The quota column, account card and tray card show each family's warmup status: "待预热", "预热中" while the request runs, and "已自动预热" once the countdown starts (hover explains a cool-down wait); a weekly window started by the user's own session shows no warmup status. Attempts are recorded in `warmup.json` in the cache directory (`~/.cache/agy-tools/warmup.json`; `%LOCALAPPDATA%\agy-tools\cache\warmup.json` on Windows) with a one-hour cooldown per account and family; account-switch probes never send warmup requests.
- **Per-account usage** (macOS): `/stats` and the usage panel show each account's tokens for a rolling 5 hours, 7 days, 30 days and all time, with an estimated cost per account; earlier requests and sessions not supervised by Agy 管家 stay listed as unattributed.
- **Experimental quota estimate** (macOS): `/stats`, the usage panel and Google AI Pro account cards also show a clearly labelled non-official token estimate per account for Gemini Neon and Gemini Helium — the 5-hour quota window, weekly, and a monthly extrapolation (`weekly × 30/7`; agy has no monthly window) — fitted from attributed usage and observed quota fractions (`input + 5.8 × output + 0.0375 × cache_read`, times a per-model weight; Neon = 1.00, Helium ≈ 0.49). Each model's raw-token figure is derived from its own attributed usage mix, ranges and the calibration source/sample count are shown on hover, other models and the Claude/GPT pool stay explicitly uncalibrated, and the parameters recalibrate by bounded least squares as new quota readings accumulate. These are local experimental estimates, not Google's quota.
- **Context at a glance** (macOS): the session header shows how full the conversation is as a ring and a percentage that turn yellow and red as it nears the length `agy` compacts it at, using the prompt tokens the model reported for its last request (never agy's local tokenizer estimate); click it for the figures (what is used against that length, labelled as the share of the auto-compaction line, how far it is, and the share of the model's window). The session list marks a conversation that is getting full with the same ring.
- **Auto-compaction threshold**: sessions started by Agy 管家 (in the app and through its terminal `agy` wrapper) ask agy to compact at 70% of the model's context window instead of agy's own ~51.2万 default — about 73.4万 on a 1M model — which keeps long sessions from losing their working context early. Choose "70%（推荐）" or "跟随 agy 默认" under 终端设置 → 上下文压缩; new sessions pick it up at once and running sessions when agy starts next (such as an account switch), with no app restart. A manually set `AGY_CLI_AUTO_COMPACT_OVERRIDE` in your environment still wins. Why 70% and not 80%/90%: agy currently loses its prompt cache when compaction runs above ~77万 tokens (the whole context is re-billed at full price) and issue #2028 reports overrides above 75% being capped at 786,432 tokens on 1.5.32/1.6.0; both [google-antigravity/antigravity-cli#2565](https://github.com/google-antigravity/antigravity-cli/issues/2565) and [#2028](https://github.com/google-antigravity/antigravity-cli/issues/2028) are still open with no fix in agy 1.6.7. The Antigravity desktop app shares the same `language_server` engine but compacts at its own ~512K default, has no user-facing threshold setting, and therefore does not reach that range; this setting only affects sessions Agy 管家 starts.
- **Switch the Antigravity app's account** (macOS): the account the app uses is tagged in account management, and any other account has a "让 Antigravity 使用此账号" action. A running app switches in place, with no restart; only when it cannot is it quit and reopened, and only after you confirm.
- **Antigravity app auto-switch** (macOS): choose a rotation group for the app under "Antigravity 自动换号" in account management, and when the account the app uses runs out of quota it moves to another account of that group by itself, with no restart. It works while Agy 管家 is running. With no group chosen the app is never switched on its own, and the rotation of `agy` sessions never touches the app.
- **Custom session names**: give a session your own name from its session list row (rename button or double-click on the title) or from the session header title. Enter or leaving the field saves, Esc cancels, and an empty name returns to the automatic conversation title (up to 60 characters). The name stays local to this computer, survives status updates, relaunch and resumed conversations, and is never sent to `agy` or changes the conversation title `agy` reports.
- **Session list context menu and real deletion**: right-click a session for 重命名, 关闭会话 and 删除会话, replacing the WebView's default menu. Closing stops a running session and removes the tab while keeping agy's history; deleting asks for confirmation, stops the session if needed, removes the tab, and permanently deletes the local agy conversation database (with its SQLite sidecars), transcript folder, summary row and usage attribution record, then drops the cached usage-ledger entry. Deletion cannot be undone.
- **Weights and aliases**: an account in a rotation group has a weight from 1 to 100 (50 until you change it): with equal weights the account whose weekly window resets earliest is tried first, then the one with more quota left; a higher weight overrides that order, and no quota threshold skips a small remainder. An alias is a short name to type in place of the e-mail. Both are set on the account card.
- **Subscription and payment details**: each account card can hold local subscription and payment details copied from Google's subscription page — plan, price with currency, monthly/yearly period, next payment date and a payment card label or last digits (never a full card number or security code). They show as a summary with a next-payment countdown and payment-card chip, expand to an in-card editor, and appear in the quota column hover tooltip. Starting one day before the next payment date, the account shows a visible renewal reminder badge ("明天续费", then "今天续费" or "续费已过 N 天" until the date is updated) in the quota column account row and account card (and, on macOS, the menu bar card and tray menu). Everything is saved only on this computer — `~/Library/Application Support/sparkle/agy-account-subscriptions.json` on macOS, `%LOCALAPPDATA%\sparkle\agy-account-subscriptions.json` on Windows — and is never read from or sent to Google; agy itself reports no billing details.
- **Commands inside a session** (macOS): type `/swap` (or `/swap ls` or `/accounts`) to list the accounts, `/swap 2`, `/swap work` or `/swap auto` (or `/swap next`) to move the session to another account and carry on with the same conversation, `/weight work 80` to change a weight, `/stats` for your usage, `/doctor` to check the setup, and `/agy-auto` for the full list. Agy 管家 answers them itself instead of passing them to the model. A swap that cannot be done leaves the session running where it is and shows the reason in the app's session banner; an automatic swap is refused up front when no peer in the group supports the model.
- **Usage statistics** (macOS): `/stats` in a session, or `agy-core stats` in a terminal, reports the requests, tokens, cache hit rate, wait for the first text, output speed and estimated cost of today, the last 7 days, the last 30 days or all time (`/stats 30d`; `--model` narrows it to a model; `--source cli|desktop` shows only sessions started in a terminal or in the app; `--json` gives the numbers for scripts; `--plain` leaves out the colours; `--width COLUMNS` lays the report out for a screen that wide; `--52w` widens the heatmap to a full year; `--palette` picks its colours; `--no-cache` reads every conversation again), with a heatmap of the last weeks, a table per model, an account table (each account's tokens for a rolling 5 hours, 7 days, 30 days and all time) and the last 14 days day by day. Account attribution is recorded for sessions supervised by Agy 管家 (sessions in the app and `agy-auto`) from this version on; earlier requests and sessions not run under supervision carry no account and are shown as unattributed. It only reads the numbers `agy` keeps on your Mac, never your conversations, and asks nothing of the network. Every request `agy` kept numbers for is counted: the model's replies, the summaries it has the model make of long conversations, and those it has since cleared from a conversation. The cost is an estimate from a dated list of public prices built into Agy 管家, not a bill: `agy` runs on your plan's quota. The report names a model that has no price; to give it one, or to correct one, write it in `~/Library/Application Support/sparkle/agy-usage-rates.json` (US dollars per million tokens, `cache_read` is optional):

  ```json
  {"gemini-4-neon": {"input": 3, "output": 15, "cache_read": 0.15}}
  ```

- **Usage panel** (macOS): the "用量统计" entry at the foot of the session column shows the same numbers in the app. One switch picks today, the last 7 days, the last 30 days or all time (all four are read together, so switching is instant): the total in tokens split into what was newly read, what the model wrote and what the cache served, the requests, cache hits, wait and speed, a chart of the days (of the weeks for a long history), the models, the accounts (each with its alias and colour, and its tokens for a rolling 5 hours, 7 days, 30 days and all time; earlier unattributed usage is listed separately), and a heatmap of the recent weeks. The estimated cost is a note at the foot, not a headline. The bar chart is keyboard navigable: press Tab to enter it, then use ←/→, Home and End to read each day. A failed refresh keeps the last numbers and states the reason in the panel.
- **Status display** (macOS): three lines under `agy`'s own status line: what the session is doing (working, waiting for you, done) with the quota left in the 5-hour and weekly windows; how full the context is, as a bar with its percentage and the distance to the length `agy` compacts it at, using the prompt tokens the model reported for its last request (no reading when none are reported); and the account, the folder and the conversation title. A session started in the app leaves the quota to the quota column, so it shows two lines: what it is doing together with the account, the folder and the title, and the context. The terminal title carries a mark for the same state. Your own status line or title command always wins, and each can be switched off in the terminal settings.
- **Session monitor** (macOS): `agy-auto --monitor` lists every session Agy 管家 runs, the ones that want you first.
- **Network proxy without TUN**: one setting for the app and the terminal. Find the proxy automatically (the macOS system proxy, then the usual local ports), type an address, or use none; a proxy already set in the environment always goes first.
- **Terminal commands** (macOS): "终端设置" links `agy-auto` and `agy-core` into `~/.local/bin` and, if you agree, makes `agy` itself run through Agy 管家, so a session you start by hand gets the same switching, status display and commands. Your own `agy` alias or function is never replaced. If it already runs `agy-auto` (for example `alias agy=agy-auto`), it is recognized as active, missing command links are repaired automatically, and your configuration stays untouched.
- **Full official CLI capabilities**: Agy 管家 is a desktop shell around the official `agy` CLI (not the separate Antigravity desktop GUI), so the CLI's own features work in its terminal: `/voice dictate` (F5 or `/record`) and `/voice live` (F6/F7) after granting microphone access; attaching images, videos and files by clipboard paste (`Ctrl+V` / `Alt+V`, `Cmd+V` or right-click paste) or by dragging files onto the terminal; `Ctrl+G` `$EDITOR` composition; terminal search and clickable links; selection copy, `/copy` and copy-on-select over OSC 52; terminal notifications (OSC 9) when enabled in `/config`; and agy's built-in ASCII fallback for inline graphics. On macOS the first voice use asks for microphone permission; if transcription is silent, allow Agy 管家 under System Settings → Privacy & Security → Microphone and restart the app (on Windows allow microphone access under Settings → Privacy & security → Microphone; if agy reports a voice permission error, run `/logout` and sign in again; dictation availability also depends on agy's account eligibility).
- **In-app updates** (macOS and Windows): checks the latest release's `latest.json` manifest, downloads the package for your platform, verifies its SHA-256 and restarts into it. Every update is one click from the banner; “更新内容” opens the GitHub release page. A failed check or download states why and offers a retry.
- **Official agy compatibility guard**: every session start checks the installed `agy` build in the background in a throwaway sandbox and notifies only if it fails twice; an hourly look announces a newer `agy` once per version when you need to act (reopen the session or run `agy update`). The About dialog shows app and `agy` CLI versions and, when a manual update is needed, copies the `agy update` command.
- **Resume sessions after quit or restart**: when quitting Agy 管家 or restarting to apply an update while sessions are running, the confirmation lists them with checkboxes, checking every resumable session by default; a session whose conversation has not started yet is disabled with an explanation. Checked sessions reopen automatically at the next launch with their conversation, account, model, proxy, working directory and custom name, once per quit/restart; a failed resume keeps the ended tab and says why, and unchecked sessions stay ended. Quitting from the menu bar tray uses the same confirmation.
- **GPU-drawn terminals**: the session on screen is drawn by the GPU (xterm's WebGL renderer), while background sessions and machines without WebGL stay on the DOM renderer; if the GPU context is lost, the terminal falls back to the DOM renderer. Right-click a terminal to turn "GPU 加速" off or on; the choice is remembered.
- **Add and fix accounts**: add an account with Google's official sign-in in an isolated temporary folder that never clears or locks the live login; each account card can refresh quota, re-login, open Google's verification link when one is requested, open the account's Google country page to check regional availability, or remove the account.
- **Proxy for one session**: type one in New Session to override the setting.
- **Bring an existing setup over** (macOS): if another status-bar tool for `agy` left accounts or settings on this Mac, a banner and Terminal settings offer a migration wizard (`agy-core migrate`). It previews everything first: which accounts and logins come over, aliases, weights, and proxy/title settings not set here yet; what Agy 管家 takes over; and what of the other tool's wiring is removed. Existing accounts, logins, aliases, weights and proxy settings are never overwritten, the other tool's vault, settings and history are never deleted, `--accounts-only` imports accounts while leaving the other tool working, keychain logins are read only after you confirm, and a completed migration can be rolled back while files still match what it left.
- **Menu bar tray** (macOS): the active account, each account's quota and renewal reminder, refresh, a new-version notice, and quick open or quit.
- **Workspace**: three columns — the session list on the left, the CLI workbench in the middle and quota on the right. Both side columns collapse to a slim rail and resize by dragging (or with arrow keys), remembering their width and visibility while the workbench keeps its minimum width; the collapsed quota rail shows a quiet activity dot while a refresh runs. Multiple session tabs, each showing how long ago it was last active ("活跃中" while it works, exact time on hover), new sessions opening at the top of the list, background sessions marked unread when they finish or need you, inline custom session names, terminal search, dark/light theme.

## Safety and privacy

- **Official CLI only**: quota reads, model lists and weekly warmup turns go through your installed `agy` process. Agy 管家 carries no OAuth client and makes no request to Google with your tokens.
- **Separate logins**: CLI sessions use an isolated login file slot, physically separate from the Antigravity app's own Keychain login. The app's login is written only when you ask to switch it or when you choose a group for the app's automatic switching, never by CLI rotation; an in-place switch is confirmed by the app's language server, and falls back to quit and reopen only with your consent.
- **Encrypted backups**: each account's OAuth backup is stored encrypted in the OS Keychain / Windows Credential Manager (`gemini-agy-backup`), and refreshed CLI tokens are harvested back into it before any switch, clear or refresh. Adding an account signs in inside an ephemeral folder, never touching the live slot or the app's login.
- **Local-only extras**: subscription and payment notes are saved only on this computer and never read from or sent to Google; the desktop window never touches raw account data directly, only through `agy-core`; and the automated test suite never calls real `agy` or Google endpoints.

## Community Support

[LINUX DO](https://linux.do/): share your experience, report issues and suggestions.

## Disclaimer

Unofficial community project, not affiliated with Google. It is a thin layer around the official `agy` CLI: all quota, plan and model data comes from `agy` itself, and this tool makes no request to Google with your tokens.

Developers: see [ARCHITECTURE.md](ARCHITECTURE.md). Licensed under [MIT](LICENSE).
