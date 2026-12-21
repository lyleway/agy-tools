# Agy 管家 (agy-tools)

Multi-account manager and quota monitor for the official Antigravity CLI (`agy`), for macOS and Windows.

Sessions run your installed `agy` itself, so your settings, MCP servers, skills, rules and history all apply.

## Preview

![Workspace with a live agy session](assets/preview-session.png)

![New session: auto-rotation or a specific account](assets/preview-new-session.png)

![Account management](assets/preview-accounts.png)

![macOS menu bar tray](assets/preview-tray.png)

## Install

### macOS

Requires macOS 12+, Python 3.10+ and the official `agy` CLI (`~/.local/bin/agy`).

```bash
curl -fsSL https://raw.githubusercontent.com/lyleway/agy-tools/main/install.sh | bash
```

Downloads the prebuilt **Agy 管家.app** (Apple Silicon and Intel) from [GitHub Releases](https://github.com/lyleway/agy-tools/releases/latest) into `/Applications`.

### Windows

Requires Windows 10/11 and the official `agy` CLI (`%LOCALAPPDATA%\agy\bin\agy.exe`).

There is no prebuilt installer yet, so build it from source (needs `pnpm`, `cargo` and `cargo-tauri`; no separate Python needed). From the repo root:

```powershell
.\install.ps1 -Build
```

## Features

- **One account per session**: pick one or let a rotation group take turns, with each account's plan and quota in view.
- **Rotation groups**: name the groups yourself (say Pro and Free, whose models differ) and put each account in one from account management. A session only rotates inside its group; an account in no group is never rotated.
- **Automatic switch when quota runs out** (auto-rotation sessions): the session reopens the same conversation on the next account of its group that supports the model and sends `继续` ("continue") to pick up. A session pinned to one account stops and tells you instead.
- **Switch mid-session** from the account chip in the session header.
- **Quota at a glance**: 5-hour and weekly limits for Gemini and Claude/GPT, with reset countdowns.
- **Switch the Antigravity app's account** (macOS): the account the app uses is tagged in account management, and any other account has a "让 Antigravity 使用此账号" action. A running app switches in place, with no restart; only when it cannot is it quit and reopened, and only after you confirm.
- **Antigravity app auto-switch** (macOS): choose a rotation group for the app under "Antigravity 自动换号" in account management, and when the account the app uses runs out of quota it moves to another account of that group by itself, with no restart. It works while Agy 管家 is running. With no group chosen the app is never switched on its own, and the rotation of `agy` sessions never touches the app.
- **Weights and aliases**: an account in a rotation group has a weight from 1 to 100 (50 until you change it): when a session has to switch, the heavier account is tried first, and quota only orders accounts of equal weight. An alias is a short name to type in place of the e-mail. Both are set on the account card.
- **Commands inside a session** (macOS): type `/swap` (or `/swap ls`) to list the accounts, `/swap 2`, `/swap work` or `/swap auto` (or `/swap next`) to move the session to another account and carry on with the same conversation, `/weight work 80` to change a weight, `/stats` for your usage, `/doctor` to check the setup, `/agy-auto` for the list. Agy 管家 answers them itself instead of passing them to the model.
- **Usage statistics** (macOS): `/stats` in a session, or `agy-core stats` in a terminal, reports the requests, tokens, cache hit rate, wait for the first text, output speed and estimated cost of today, the last 7 days, the last 30 days or all time (`/stats 30d`; `--model` narrows it to a model; `--json` gives the numbers for scripts, `--plain` leaves out the colours, `--width` sets the width the report is laid out for and `--no-cache` reads every conversation again), with a heatmap of the last weeks, a table per model and the last 14 days day by day. It only reads the numbers `agy` keeps on your Mac, never your conversations, and asks nothing of the network. Every request `agy` kept numbers for is counted: the model's replies, the summaries it has the model make of long conversations, and those it has since cleared from a conversation. The cost is an estimate from a dated list of public prices built into Agy 管家, not a bill: `agy` runs on your plan's quota. The report names a model that has no price; to give it one, or to correct one, write it in `~/Library/Application Support/sparkle/agy-usage-rates.json` (US dollars per million tokens, `cache_read` is optional):

  ```json
  {"gemini-4-neon": {"input": 3, "output": 15, "cache_read": 0.15}}
  ```

- **Status display** (macOS): two lines under `agy`'s own status line show what the session is doing (working, waiting for you, done), the quota left in the 5-hour and weekly windows, the context used, the account, the folder and the conversation title; the terminal title carries a mark for the same state. Your own status line or title command always wins, and each can be switched off in the terminal settings.
- **Session monitor** (macOS): `agy-auto --monitor` lists every session Agy 管家 runs, the ones that want you first.
- **Network proxy without TUN**: one setting for the app and the terminal. Find the proxy automatically (the macOS system proxy, then the usual local ports), type an address, or use none; a proxy already set in the environment always goes first.
- **Terminal commands** (macOS): "终端设置" links `agy-auto` and `agy-core` into `~/.local/bin` and, if you agree, makes `agy` itself run through Agy 管家, so a session you start by hand gets the same switching, status display and commands. Your own `agy` alias or function is never replaced.
- **Fix an account in place**: refresh it, re-login, or open Google's verification link.
- **Proxy for one session**: type one in New Session to override the setting.
- **Menu bar tray** (macOS): the active account, each account's quota, and refresh.
- **Workspace**: multiple session tabs, terminal search, dark/light theme.

## Moving from agy-bar (macOS)

Agy 管家 has agy-bar's everyday features (the status display, `/swap`, `/stats`, the proxy that needs no TUN, the session state in the title) and can take over its accounts, so you can move over and run only this one; where it differs is listed at the end. When Agy 管家 starts and finds agy-bar, a banner offers the move; the same is under "终端设置" (the sidebar button and the menu).

1. Open "查看并迁移". It shows what would happen and changes nothing, and it does not open agy-bar's keychain.
2. Press "开始迁移". If macOS asks to let Agy 管家 read agy-bar's keychain items, choose Allow: that is where agy-bar keeps the logins. Your accounts come over with their logins, rotation groups, weights (a weight of 0 in agy-bar becomes "chosen by hand", in no group) and aliases that are valid and free, and the proxy and title settings you have not set here yet. Nothing that already exists in Agy 管家 is overwritten.
3. Agy 管家 then takes over what agy-bar was wired into: the hook, the commands in `~/.local/bin`, and `agy` running through `agy-auto`. agy-bar's own status line and title entries, hook, skills (`/swap`, `/stats`), command, shell lines and runtime folder are taken out. Its vault, settings and history are never deleted.
4. Open a new terminal and type `agy`. It runs on that terminal's `python3`, which must be 3.10 or newer; if it is older, `agy` says so instead of starting, and "停用" under "终端设置" brings the plain `agy` back.

"只带走账号" brings the accounts only and leaves agy-bar as it is, to run both for a while (both install a `/swap`, so do not leave them side by side for long). "撤销迁移" in the same dialog, or `agy-core migrate --rollback`, puts back everything the migration changed; a file you edited since is left as you have it. From a terminal, `agy-core migrate` previews, `--apply` migrates and `--accounts-only` limits it to the accounts.

Where it differs from agy-bar: the usage statistics count requests and days, not conversations; their prices are a dated list built in (plus your own file) instead of synced from the net; the usage agy-bar wrote into its own ledger is not imported, since everything is read again from what `agy` itself saved; the status display has none of agy-bar's token totals, cost, cache timer, wait for the first text, output speed, git change counts or proxy port; the app has no statistics page, only `/stats` and `agy-core stats`; and `/stats` takes only its own options, so a question typed after it gets the usage line, not an answer from the model. Because requests `agy` has cleared from a conversation are counted too, and the summaries it makes of long conversations, the numbers come out larger than agy-bar's for the same history. The output speed counts the tokens spent thinking as written, since the wait for the first text does not grow with them, so it reads higher than agy-bar's, which sets only the visible text against the time; the wait for the first text itself is measured the same way as there. Agy 管家 has no counterpart to agy-bar's themes and presets, its `handoff` into a new conversation (Agy 管家 carries on in the same conversation), `/swap refresh` and `/swap cancel`, which answer with how `/swap` is written (a switch happens at once, and the quotas shown are the ones Agy 管家 last checked, with how long ago), `/monitor` and the `!stats`, `!swap`, `!accounts`, `!monitor` and `!doctor` spellings inside a session (`agy-auto --monitor` lists the sessions from a terminal), its own sign-in and vault import, backup and restore (accounts are added through the official sign-in), its terminal commands that list the accounts or switch the live one outside a session (the app and `/swap` in a session do that), `title "text"` for a tab title of your own, switching to another account before `agy` starts when the one logged in is out of quota (a session starts on it and moves on when its first message is turned away), or Linux and, for the features marked macOS above, Windows. The migration is built and tested against the files agy-bar's own installer writes, for 1.5.7 and 1.5.8; if you run another release and something looks different in the preview, stop there and open an issue.

## Community Support

[LINUX DO](https://linux.do/): share your experience, report issues and suggestions.

## Disclaimer

Unofficial community project, not affiliated with Google. It is a thin layer around the official `agy` CLI: all quota, plan and model data comes from `agy` itself, and this tool makes no request to Google with your tokens.

Developers: see [ARCHITECTURE.md](ARCHITECTURE.md). Licensed under [MIT](LICENSE).
