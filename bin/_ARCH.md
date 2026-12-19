# bin — CLI Entrypoints

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

Thin executable wrappers that add the repository root to `sys.path` and delegate to `agylib` entrypoints; `agy-core`, `agy-auto` and the two hook scripts are also bundled directly into the desktop application package.
The two `.sh` hook scripts run directly inside `agy` lifecycle hooks (`PreInvocation` runs before every model call and stays minimal).

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `agy-auto` | Core | `agy-auto` CLI wrapper delegating to `agylib.cli_auto`; fast-paths `--guard` and `--inline` so hook calls avoid importing the supervisor; checks Python ≥ 3.10 and caches bytecode in the user cache like `agy-core`, so running from the app bundle leaves it as shipped. | ✅ |
| `agy-auto-guard` | Core | `PreInvocation` hook script: hands a message starting with `/` to `agy-auto --inline` (the one that started the session, `AGY_AUTO_BIN`, else the one beside it) and prints its answer; otherwise answers `{}` immediately for supervised or dismissed sessions and runs `agy-auto --guard` once for the rest. It starts no process unless it hands something on. | ✅ |
| `agy-auto-hook` | Core | `Stop` hook script forwarding stop payloads to the supervising `AGY_AUTO_EVENTS` file while always replying `{}`. | ✅ |
| `agy-core` | Core | `agy-core` CLI wrapper used by the desktop app: checks Python ≥ 3.10 before importing `agylib.cli_core`. | ✅ |
| `agy-use` | Helper | `agy-use` wrapper delegating to `agylib.cli_account.use_main` to switch the active `agy` account login. | ✅ |
| `agy-who` | Helper | `agy-who` wrapper delegating to `agylib.cli_account.who_main` to print the current active `agy` account. | ✅ |
| `agyq` | Helper | `agyq` wrapper delegating to `agylib.cli_quota.main` to render single or multi-account quota overviews. | ✅ |

## Module Dependencies

- Depends on: [`agylib`](../agylib/_ARCH.md)
- Used by: None
- External libraries: None (Python standard library only)
