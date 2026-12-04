# agy-tools (Agy Manager)

Multi-account manager and quota monitor for the official Antigravity CLI (`agy`), for macOS and Windows.

Every session runs your installed `agy` in a real PTY / ConPTY terminal, so your `agy` settings, MCP servers, skills, rules and conversation history apply as they are. There is no reverse proxy, no ACP layer and no injected prompt.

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

Downloads the prebuilt **Agy 管家.app** (Apple Silicon and Intel) from [GitHub Releases](https://github.com/lyleway/agy-tools/releases/latest) into `/Applications`. To build from source instead (needs `pnpm`, `cargo` and `cargo-tauri`):

```bash
curl -fsSL https://raw.githubusercontent.com/lyleway/agy-tools/main/install.sh | bash -s -- --build
```

### Windows

Requires Windows 10/11 (x64 or ARM64) and the official `agy` CLI (`%LOCALAPPDATA%\agy\bin\agy.exe`). Portable Python and `agy-hook.exe` are bundled in the installer.

```powershell
irm https://raw.githubusercontent.com/lyleway/agy-tools/main/install.ps1 | iex
```

To build from source (needs `pnpm`, `cargo` and `cargo-tauri`), run `.\install.ps1 -Build` from the repo root.

## Features

- **Account per session**: pick auto-rotation or pin a specific account in the New Session dialog, with each account's tier, Gemini 4 Neon/Carbon support and Gemini/Claude quota in view.
- **Auto-rotation**: when `agy`'s Stop hook reports an exhausted quota, the session moves to the next rotation account that supports its model and resumes the same conversation (`--conversation=<id>`).
- **Mid-session switch**: click the account chip in the session header to continue the conversation (`--resume`) under another account.
- **Quota overview**: Ultra / Pro / Free badges, 5-hour and weekly windows for Gemini and Claude/GPT with reset countdowns, egress region and per-account model list.
- **Per-account refresh and recovery**: refresh a single account, open Google's verification link when an account must verify itself, or re-login when its auth fails.
- **Your Antigravity app login stays yours**: sessions use an isolated token file (`AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1`). Only an automatic rotation hand-off moves the app's login, and only between rotation accounts while the app is still signed in as the account being replaced.
- **Proxy**: a per-session proxy (`http`, `https`, `socks5`, `socks5h`) and an optional default proxy for quota refreshes, Google sign-in and in-app updates.
- **Menu bar tray (macOS)**: active slot, per-account quota, single-account or full refresh.
- **Workspace**: multi-session tabs (`⌘1…⌘9`), terminal search, dark/light theme.
- **Terminal commands**: `agy-auto`, `agyq`, `agy-who`, `agy-use`.

## How quota is fetched

Sessions are the official `agy` binary. Quota, tier and model data are not: the app refreshes them by calling Google OAuth and Cloud Code (`v1internal`) directly with each account's saved refresh token, using the OAuth client read from the installed `agy` binary and `agy`'s `User-Agent` (Cloud Code refuses other clients). The `agyq` command instead runs `agy -p /usage` behind a read-only local loopback relay.

## Docs

[ARCHITECTURE.md](ARCHITECTURE.md) covers modules and data flows.

## Disclaimer

Unofficial community project, not affiliated with Google. Direct quota queries reuse the OAuth client of `agy` and its `User-Agent`; whether that is acceptable under Google's terms is your call. Use at your own risk.

## License

[MIT](LICENSE)
