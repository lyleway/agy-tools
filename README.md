# Agy 管家 (agy-tools)

Multi-account manager and quota monitor for the official Antigravity CLI (`agy`), for macOS and Windows.

Sessions run your installed `agy` itself, so your settings, MCP servers, skills, rules and history all apply.

## Preview

Screenshots show the app's simulated demo data, not a real account.

![Workspace with a live agy session](assets/preview-session.png)

![Context usage details from the session header](assets/preview-context.png)

![Usage statistics panel with per-account token usage and an experimental quota-estimate card](assets/preview-usage.png)

![New session: auto-rotation or a specific account](assets/preview-new-session.png)

![Account management: quotas, rotation groups, weights, aliases, subscription details and Antigravity auto-switch](assets/preview-accounts.png)

![Subscription and payment details with the renewal reminder on an account card](assets/preview-subscription.png)

![Terminal settings: terminal commands and session display switches](assets/preview-terminal.png)

![macOS menu bar tray with the renewal reminder](assets/preview-tray.png)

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

- **One account per session**: pick one or let a rotation group take turns, with each account's plan and quota in view.
- **Rotation groups**: name the groups yourself (say Pro and Free, whose models differ) and put each account in one from account management. A session only rotates inside its group; an account in no group is never rotated.
- **Automatic switch when quota runs out** (auto-rotation sessions): the session reopens the same conversation on the next account of its group that supports its model and sends `继续` ("continue") to pick up. If the current model family has no usable quota, it falls back to the other family with a mapped model (`gemini-4-neon-xhigh` for Gemini, `claude-sonnet-5-5-high` for Claude Sonnet 5.5, or a listed same-family fallback) and updates the session's model; an other-family remainder below 20% is not chased. When every account and family is out of usable quota, an automatic session stays `exhausted` showing a countdown and retries at the earliest 5-hour/weekly reset (or backs off when no reset time is known) while agy stays alive. A session pinned to one account stops and tells you instead.
- **Use expiring weekly quota** (auto-rotation sessions): when a group-mate's weekly window for either family resets within 6 hours and earlier than the corresponding current window, the session waits until it has been idle for 30 seconds with no running turn, subagent or pending question, then moves there, reopens the same conversation and sends `继续` so the soon-to-be-refreshed quota is used instead of overwritten. Qualified targets (at least 20% left) are drained first, including the other family with its mapped model; a <20% tail is swept only for the current family, freshly confirmed, and never below 5%. For qualified targets inside the 6-hour window the earliest reset wins over account weight (ties then weight and quota); outside it weights order as before. Pinned sessions and sessions that are working are never moved; each move is recorded in the journal and followed by a cooldown.
- **Switch mid-session** from the account chip in the session header: a running session switches to the account you pick in place (same terminal and conversation), without reopening it.
- **Quota at a glance**: 5-hour and weekly limits for Gemini and Claude/GPT, with reset countdowns. Account lists (sidebar, account management, pickers and tray menu) can be ordered by quota left, or switched to the weekly reset time with the "按周限排序" toggle; the choice is remembered.
- **Per-account usage** (macOS): `/stats` and the usage panel show each account's tokens for a rolling 5 hours, 7 days, 30 days and all time, with an estimated cost per account; earlier requests and sessions not supervised by Agy 管家 stay listed as unattributed.
- **Experimental quota estimate** (macOS): `/stats`, the usage panel and Google AI Pro account cards also show a clearly labelled non-official token estimate per account for Gemini Neon and Gemini Helium — the 5-hour quota window, weekly, and a monthly extrapolation (`weekly × 30/7`; agy has no monthly window) — fitted from attributed usage and observed quota fractions (`input + 5.8 × output + 0.0375 × cache_read`, times a per-model weight; Neon = 1.00, Helium ≈ 0.49). Each model's raw-token figure is derived from its own attributed usage mix, ranges and the calibration source/sample count are shown on hover, other models and the Claude/GPT pool stay explicitly uncalibrated, and the parameters recalibrate by bounded least squares as new quota readings accumulate. These are local experimental estimates, not Google's quota.
- **Context at a glance** (macOS): the session header shows how full the conversation is as a ring and a percentage that turn yellow and red as it nears the length `agy` compacts it at; click it for the figures (what is used against that length, how far it is, and the share of the model's window). The session list marks a conversation that is getting full with the same ring.
- **Switch the Antigravity app's account** (macOS): the account the app uses is tagged in account management, and any other account has a "让 Antigravity 使用此账号" action. A running app switches in place, with no restart; only when it cannot is it quit and reopened, and only after you confirm.
- **Antigravity app auto-switch** (macOS): choose a rotation group for the app under "Antigravity 自动换号" in account management, and when the account the app uses runs out of quota it moves to another account of that group by itself, with no restart. It works while Agy 管家 is running. With no group chosen the app is never switched on its own, and the rotation of `agy` sessions never touches the app.
- **Weights and aliases**: an account in a rotation group has a weight from 1 to 100 (50 until you change it): qualified accounts (at least 20% left) whose weekly window resets within 6 hours are tried by earliest reset first (ties then weight and quota); outside that window the heavier account is tried first, then enough quota (a 5-hour reset only restores the rate) and weekly expiry urgency, then the account with more quota left. An alias is a short name to type in place of the e-mail. Both are set on the account card.
- **Subscription and payment details** (macOS): each account card can hold local subscription and payment details copied from Google's subscription page — plan, price with currency, monthly/yearly period, next payment date and a payment card label or last digits (never a full card number or security code). They show as a summary with a next-payment countdown and payment-card chip, expand to an in-card editor, and appear in the sidebar hover tooltip. Starting one day before the next payment date, the account shows a visible renewal reminder badge ("明天续费", then "今天续费" or "续费已过 N 天" until the date is updated) in the sidebar account row, account card, menu bar card and tray menu. Everything is saved only on this Mac in `~/Library/Application Support/sparkle/agy-account-subscriptions.json` and never read from or sent to Google; agy itself reports no billing details.
- **Commands inside a session** (macOS): type `/swap` (or `/swap ls`) to list the accounts, `/swap 2`, `/swap work` or `/swap auto` (or `/swap next`) to move the session to another account and carry on with the same conversation, `/weight work 80` to change a weight, `/stats` for your usage, `/doctor` to check the setup, `/agy-auto` for the list. Agy 管家 answers them itself instead of passing them to the model. A swap that cannot be done leaves the session running where it is and shows the reason in the app's session banner; an automatic swap is refused up front when no peer in the group supports the model.
- **Usage statistics** (macOS): `/stats` in a session, or `agy-core stats` in a terminal, reports the requests, tokens, cache hit rate, wait for the first text, output speed and estimated cost of today, the last 7 days, the last 30 days or all time (`/stats 30d`; `--model` narrows it to a model; `--json` gives the numbers for scripts, `--plain` leaves out the colours, `--width` sets the width the report is laid out for and `--no-cache` reads every conversation again), with a heatmap of the last weeks, a table per model, an account table (each account's tokens for a rolling 5 hours, 7 days, 30 days and all time) and the last 14 days day by day. Account attribution is recorded for sessions supervised by Agy 管家 (sessions in the app and `agy-auto`) from this version on; earlier requests and sessions not run under supervision carry no account and are shown as unattributed. It only reads the numbers `agy` keeps on your Mac, never your conversations, and asks nothing of the network. Every request `agy` kept numbers for is counted: the model's replies, the summaries it has the model make of long conversations, and those it has since cleared from a conversation. The cost is an estimate from a dated list of public prices built into Agy 管家, not a bill: `agy` runs on your plan's quota. The report names a model that has no price; to give it one, or to correct one, write it in `~/Library/Application Support/sparkle/agy-usage-rates.json` (US dollars per million tokens, `cache_read` is optional):

  ```json
  {"gemini-4-neon": {"input": 3, "output": 15, "cache_read": 0.15}}
  ```

- **Usage panel** (macOS): the "用量统计" entry at the foot of the sidebar shows the same numbers in the app. One switch picks today, the last 7 days, the last 30 days or all time (all four are read together, so switching is instant): the total in tokens split into what was newly read, what the model wrote and what the cache served, the requests, cache hits, wait and speed, a chart of the days (of the weeks for a long history), the models, the accounts (each with its alias and colour from the sidebar, and its tokens for a rolling 5 hours, 7 days, 30 days and all time; earlier unattributed usage is listed separately), and a heatmap of the recent weeks. The estimated cost is a note at the foot, not a headline. The bar chart is keyboard navigable: press Tab to enter it, then use ←/→, Home and End to read each day. A failed refresh keeps the last numbers and states the reason in the panel.
- **Status display** (macOS): three lines under `agy`'s own status line: what the session is doing (working, waiting for you, done) with the quota left in the 5-hour and weekly windows; how full the context is, as a bar with its percentage and the distance to the length `agy` compacts it at; and the account, the folder and the conversation title. A session started in the app leaves the quota to the account list in the sidebar, so it shows two lines: what it is doing together with the account, the folder and the title, and the context. The terminal title carries a mark for the same state. Your own status line or title command always wins, and each can be switched off in the terminal settings.
- **Session monitor** (macOS): `agy-auto --monitor` lists every session Agy 管家 runs, the ones that want you first.
- **Network proxy without TUN**: one setting for the app and the terminal. Find the proxy automatically (the macOS system proxy, then the usual local ports), type an address, or use none; a proxy already set in the environment always goes first.
- **Terminal commands** (macOS): "终端设置" links `agy-auto` and `agy-core` into `~/.local/bin` and, if you agree, makes `agy` itself run through Agy 管家, so a session you start by hand gets the same switching, status display and commands. Your own `agy` alias or function is never replaced. If it already runs `agy-auto` (for example `alias agy=agy-auto`), it is recognized as active, missing command links are repaired automatically, and your configuration stays untouched.
- **In-app updates** (macOS and Windows): checks the latest release's `latest.json` manifest, downloads the package for your platform, verifies its SHA-256 and restarts into it. Every update is one click from the banner; “更新内容” opens the GitHub release page. A failed check or download states why and offers a retry.
- **Resume sessions after quit or restart**: when quitting Agy 管家 or restarting to apply an update while sessions are running, the confirmation lists them with checkboxes, checking every resumable session by default; a session whose conversation has not started yet is disabled with an explanation. Checked sessions reopen automatically at the next launch with their conversation, account, model, proxy and working directory, once per quit/restart; a failed resume keeps the ended tab and says why, and unchecked sessions stay ended. Quitting from the menu bar tray uses the same confirmation.
- **GPU-drawn terminals**: the session on screen is drawn by the GPU (xterm's WebGL renderer), while background sessions and machines without WebGL stay on the DOM renderer; if the GPU context is lost, the terminal falls back to the DOM renderer. Right-click a terminal to turn "GPU 加速" off or on; the choice is remembered.
- **Fix an account in place**: refresh it, re-login, or open Google's verification link.
- **Proxy for one session**: type one in New Session to override the setting.
- **Menu bar tray** (macOS): the active account, each account's quota, and refresh.
- **Workspace**: multiple session tabs, terminal search, dark/light theme.

## Community Support

[LINUX DO](https://linux.do/): share your experience, report issues and suggestions.

## Disclaimer

Unofficial community project, not affiliated with Google. It is a thin layer around the official `agy` CLI: all quota, plan and model data comes from `agy` itself, and this tool makes no request to Google with your tokens.

Developers: see [ARCHITECTURE.md](ARCHITECTURE.md). Licensed under [MIT](LICENSE).
