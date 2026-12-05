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

- **One account per session**: pick one or let it rotate, with each account's plan and quota in view.
- **Automatic switch when quota runs out**: the session reopens the same conversation on the next account that supports the model and sends `继续` ("continue") to pick up.
- **Switch mid-session** from the account chip in the session header.
- **Quota at a glance**: 5-hour and weekly limits for Gemini and Claude/GPT, with reset countdowns.
- **Fix an account in place**: refresh it, re-login, or open Google's verification link.
- **Proxy**: per session, or a default one.
- **Menu bar tray** (macOS): the active account, each account's quota, and refresh.
- **Workspace**: multiple session tabs, terminal search, dark/light theme.

## Disclaimer

Unofficial community project, not affiliated with Google. Quota and plan data come from `agy` itself; this tool makes no request to Google with your tokens.

Each account's login is kept in your OS credential store and moved into `agy`'s own login file when a session switches. An automatic switch can also move your Antigravity app's login, only between your rotation accounts. Whether that is within Google's terms for Antigravity is Google's call, not this project's; use it at your own risk.

Developers: see [ARCHITECTURE.md](ARCHITECTURE.md). Licensed under [MIT](LICENSE).
