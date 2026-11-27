# agy-tools (Agy Manager)

A cross-platform (**macOS & Windows**) multi-account desktop manager, native ACP chat workspace, and quota monitor for the official Antigravity CLI (`agy`).

> **Official `agy acp` Native Workspace — Zero Prompt Injection, True Multi-Modal UX, Automatic Account Rotation**  
> Desktop sessions launch the official `agy acp` stdio JSON-RPC engine directly — **reusing your existing `agy` configuration, MCP servers, skills, rules, and conversation history** without system prompt injection or unofficial API spoofing. Unlike terminal PTY wrappers, you get native multi-line text editing (`⌘+Backspace` word deletion, `Enter` send vs. `Shift+Enter` newline, full IME safety), copyable Markdown/Diff cards, interactive permission/schema dialogs, image clipboard & drag-drop context, `@` workspace file mentions, and instant live model/thinking-depth/permission switching. Account backups stay encrypted in your OS Keychain / Credential Manager (`gemini-agy-backup`), while CLI rotation writes only to the isolated CLI file slot (`~/.gemini/antigravity-cli/antigravity-oauth-token`)—isolated from your Antigravity app sign-in (`gemini/antigravity`), which an automatic switch moves only between accounts in your auto-rotation list and only while the app is still on the exhausted account (pinned sessions, manual switches, and quota refreshes never touch it), with zero-lock concurrent Cloud Code HTTPS quota refreshes. Terminal users continue to enjoy the `agy-auto`, `agyq`, `agy-who`, and `agy-use` CLI suite.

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

- **Native ACP Chat Workspace**: Full React conversation timeline with collapsible AI thinking blocks, AST-rendered Markdown with one-click code copy, unified line-diff previews (`DiffView`), tool execution cards, live context token meter, and in-session text search (`⌘F`).
- **Native Multimodal Input & Controls**: Native `<textarea>` editing (OS word deletion, selection, `Shift+Enter` newlines, IME protection), image paste (`⌘V`) & OS file drag-and-drop thumbnails, `@` workspace file completion, `/` slash command completion, and live dropdowns to change **model**, **thinking depth**, and **permission mode** mid-session without restarting.
- **Interactive Tool Approvals & Structured Forms**: Native button cards for `session/request_permission` and dynamic JSON Schema forms for `elicitation/create` requests.
- **Subscription Tiers & Quota Overview**: Monitor 5-hour and weekly quota windows across Gemini and Claude/GPT model families, reset countdowns, **Ultra / Pro / Free** membership badges, current egress IP region codes (`US`, `TW`, `JP`, etc.), and per-account model catalogs (highlighting `Leaving Soon` and `New` models).
- **Per-Account Refresh & One-Click Recovery**: Refresh any single account on demand with scoped loading feedback, surface Google's `verify_url` directly with a **Verify** action when an account triggers an eligibility check, and jump straight to **Re-login** on auth failures.
- **Seamless Account Rotation & Live Account Switch**: Auto-rotating sessions detect quota exhaustion via `agy` Stop hooks & trailing 429 checks, select the next eligible healthy account supporting the active model, resume the exact `session_id` via `session/resume`, and automatically resend your continuation prompt. You can also click the header account chip anytime to switch accounts **live in-place** without losing conversation scrollback, or reload recent conversations (`session/load`) cleanly.
- **macOS Menu Bar & System Tray**: Click the tray icon anytime to view the active slot, per-account tiers/quotas, auto-rotation status, collapsible cards, single-account or full quota refresh, or bring back the main window.
- **Per-Session & Default Network Proxy**: Start individual sessions behind an `http://`, `https://`, `socks5://`, or `socks5h://` proxy right from the New Session dialog (with recent chips and credential masking), and configure an optional app default proxy for quota refreshes, Google sign-in, and in-app updates—no system-wide TUN mode required.
- **CLI Supervisor Included**: Run `agy-auto` in any terminal when you want raw CLI supervision, `agyq` for quota matrices, or `agy-who`/`agy-use` for credential slot management.

## Architecture & Docs

For internal architecture, module layout, and data flows, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Disclaimer

This project simply wraps and unifies the management of the official `agy` CLI—including fetching quota information and driving `agy acp` directly through the official binary—in full compliance with official usage guidelines.

## License

[MIT](LICENSE)
