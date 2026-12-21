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

On Windows, **Account Management** detects the installed Antigravity desktop app and can open it
for an account change. In Antigravity, go to **Settings → Account**, sign out, and sign in to the
other Google account.

## Features

- **One account per session**: pick one or let a rotation group take turns, with each account's plan and quota in view.
- **Rotation groups**: name the groups yourself (say Pro and Free, whose models differ) and put each account in one from account management. A session only rotates inside its group; an account in no group is never rotated.
- **Automatic switch when quota runs out** (auto-rotation sessions): the session reopens the same conversation on the next account of its group that supports the model and sends `继续` ("continue") to pick up. A session pinned to one account stops and tells you instead.
- **Switch mid-session** from the account chip in the session header.
- **Quota at a glance**: 5-hour and weekly limits for Gemini and Claude/GPT, with reset countdowns.
- **Switch the Antigravity app's account** (macOS): the account the app uses is tagged in account management, and any other account has a "让 Antigravity 使用此账号" action. A running app switches in place, with no restart; only when it cannot is it quit and reopened, and only after you confirm.
- **Antigravity app auto-switch** (macOS): choose a rotation group for the app under "Antigravity 自动换号" in account management, and when the account the app uses runs out of quota it moves to another account of that group by itself, with no restart. It works while Agy 管家 is running. With no group chosen the app is never switched on its own, and the rotation of `agy` sessions never touches the app.
- **Fix an account in place**: refresh it, re-login, or open Google's verification link.
- **Proxy**: per session, or a default one.
- **Menu bar tray** (macOS): the active account, each account's quota, and refresh.
- **Workspace**: multiple session tabs, terminal search, dark/light theme.

## Community Support

[LINUX DO](https://linux.do/): share your experience, report issues and suggestions.

## Disclaimer

Unofficial community project, not affiliated with Google. It is a thin layer around the official `agy` CLI: all quota, plan and model data comes from `agy` itself, and this tool makes no request to Google with your tokens.

Developers: see [ARCHITECTURE.md](ARCHITECTURE.md). Licensed under [MIT](LICENSE).
