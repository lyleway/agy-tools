# agy-tools (Agy Manager)

A cross-platform (**macOS & Windows**) multi-account desktop manager and quota monitor for the official Antigravity CLI (`agy`).

> **100% Native Official `agy` CLI — Zero Extra Prompts, Zero Token Overhead, No API Spoofing**  
> Every session runs the official `agy` binary directly inside a real PTY / ConPTY terminal, **reusing your existing `agy` CLI and client configuration** (settings, MCP servers, skills, rules, and conversation history). **No injected system prompts, no extra wrapper toolkits, and zero extra token overhead** (unlike generic ACP clients or wrappers that may inject additional prompts and tool schemas). **No reverse-engineered APIs, no protocol spoofing, and not even ACP** — running a session here is 100% identical to using Antigravity CLI directly in your own terminal. Account switching only swaps your already-authenticated login backup in the OS credential slot (macOS Keychain or Windows Credential Manager) between runs, while quota and tier metadata are observed passively via a read-only local loopback relay.

## Preview

![Agy Manager Workspace & Live Official agy Session](assets/preview-session.png)

![New Session — Choose Auto-Rotation or Specific Account & Model](assets/preview-new-session.png)

![Account Management with Ultra / Pro / Free Tiers & Quotas](assets/preview-accounts.png)

![macOS Menu Bar Tray Popover](assets/preview-tray.png)

## One-Line Install (macOS & Windows)

### macOS

Requires macOS 12+, Python 3.10+, and the official `agy` CLI installed (`~/.local/bin/agy`).

```bash
curl -fsSL https://raw.githubusercontent.com/lyleway/agy-tools/main/install.sh | bash
```

This downloads the prebuilt desktop app for your Mac (**Apple Silicon `arm64` & Intel `x86_64`**) from [GitHub Releases](https://github.com/lyleway/agy-tools/releases/latest) and installs **Agy 管家.app** to `/Applications` (no Rust or Node.js required).

> **Build from source**:
> ```bash
> curl -fsSL https://raw.githubusercontent.com/lyleway/agy-tools/main/install.sh | bash -s -- --build
> ```

### Windows

Requires Windows 10/11 (x64 or ARM64) and the official `agy` CLI (`%LOCALAPPDATA%\agy\bin\agy.exe`). Portable Python and `agy-hook.exe` are bundled in the installer.

```powershell
irm https://raw.githubusercontent.com/lyleway/agy-tools/main/install.ps1 | iex
```

> **Build from source** (from repo root with `pnpm`, `cargo`, and `cargo-tauri`):
> ```powershell
> .\install.ps1 -Build
> ```

## Features

- **Subscription Tiers & Quota Overview**: Monitor 5-hour and weekly quota windows across Gemini and Claude/GPT model families, reset countdowns, **Ultra / Pro / Free** membership badges, current egress IP region codes (`US`, `TW`, `JP`, etc.), and per-account model catalogs (highlighting `Leaving Soon` and `New` models).
- **Per-Account Refresh & One-Click Recovery**: Refresh any single account on demand with scoped loading feedback, surface Google's `verify_url` directly with a **Verify** action when an account triggers an eligibility check, and jump straight to **Re-login** on auth failures.
- **Seamless Account Rotation & Per-Session Account Selection**: Pick **Auto-rotation** or pin any **specific account** directly in the New Session dialog (with live Gemini/Claude quotas, tiers, and Gemini 4 Neon/Carbon support badges). For rotating sessions, automatically detects quota exhaustion via official `agy` Stop hooks, selects the next eligible account with the highest remaining quota that supports the session's model, and resumes the exact same `conversation_id`.
- **Your Antigravity App Login Stays Yours**: Every session runs `agy` against an isolated token file (`AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1`), so token refreshes never overwrite the login of the Antigravity app. Refreshing quota, starting or pinning a session, adding or switching accounts never touch it. Only an *automatic* rotation hand-off moves the app along, and only between accounts in the rotation pool while the app is still signed in as the account being replaced.
- **Instant Account Switch**: Click the active account chip in the session header to switch accounts mid-conversation (automatically falls back to the target account's default model if the original model is unsupported).
- **macOS Menu Bar Tray**: Click the status bar icon anytime to view the active slot, per-account tiers/quotas, auto-rotation status, collapsible cards, single-account or full quota refresh, or bring back the main window.
- **Per-Session & Default Network Proxy**: Start individual sessions behind an `http://`, `https://`, `socks5://`, or `socks5h://` proxy right from the New Session dialog (with recent chips and credential masking), and configure an optional app default proxy for quota refreshes, Google sign-in, and in-app updates—no system-wide TUN mode required.
- **Clean Native Workspace**: Built with Tauri v2, React 19, and xterm.js. Multi-session tabs with `⌘1…⌘9` shortcuts, terminal search, dark/light theme toggle, and a collapsible single-line account summary bar.

## Why Native PTY + Supervisor (vs. ACP Clients)

| Dimension | `agy-tools` (Native PTY + Supervisor) | ACP-Based Clients |
| --- | --- | --- |
| **Fidelity & Features** | Runs the official `agy` binary directly in a real PTY — 100% native tool approvals, MCP output, slash commands, shortcuts, and TUI rendering with zero protocol loss. | Must translate agent events into generic JSON-RPC messages and redraw UI; newly added CLI behaviors often lag or lose detail. |
| **Multi-Account Rotation** | Built-in parent supervisor + an isolated per-machine token slot + Stop hook detection: automatically switches to a healthy account with remaining quota mid-conversation and resumes the exact `--conversation=<id>`. | Supports configuring multiple `antigravity-acp` `providerInstances` and switching between them manually, without automatic mid-conversation quota-exhaustion handoff. |
| **Cross-Account Awareness** | Aggregates per-account tiers (`Ultra`/`Pro`/`Free`), region eligibility, egress IP, and model catalogs (e.g. Gemini 4 access) across all saved accounts before you start or rotate. | Probes quota per configured `providerInstance`, without unified cross-account tier, region, or Gemini 4 catalog comparison. |
| **Zero Overhead & Upgrade-Safe** | Zero extra system prompts or wrapper token overhead; immune to upstream `agy` UI/model/tool updates as long as CLI flags and Stop hooks remain intact. | May inject adapter prompts/tool schemas and requires protocol schema updates as upstream CLIs evolve. |

## Architecture & Docs

For internal architecture, module layout, and data flows, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Disclaimer

This project simply wraps and unifies the management of the official `agy` CLI—including fetching quota information—in full compliance with official usage guidelines.

## License

[MIT](LICENSE)
