# agy-tools Repository Root

> Overall Architecture: [ARCHITECTURE.md](ARCHITECTURE.md)

## Overview

`agy Manager`: a multi-account desktop manager and rotation tool for the official Antigravity CLI (`agy`), composed of the Python core (`agylib`) and the Tauri desktop app (`desktop`).
CLI entrypoints live in `bin`, automated tests live in `tests`, and full architecture details are in `ARCHITECTURE.md`.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `.gitignore` | Config | Ignored build artifacts, caches, and personal rules files. | — |
| `.github/` | Config | GitHub Actions: CI checks for Python, Rust, and desktop; the release build (macOS app archives, Windows setup) that drafts a GitHub release from a version tag; and the desktop toolchain setup (`actions/setup-desktop`) both of them share. | — |
| `ARCHITECTURE.md` | Doc | System architecture: three-layer design, module navigation, data flows, storage locations, dependencies, build-from-source steps, and invariants. | — |
| `LICENSE` | Doc | MIT open-source license. | — |
| `README.md` | Doc | Product page for users (English): what the app does, screenshots, requirements and install, features, community support, and the disclaimer, with a link to the Chinese page. Implementation details live in `ARCHITECTURE.md`. | — |
| `README.zh-CN.md` | Doc | 面向用户的中文产品说明：应用能力、截图、系统要求与安装、完整功能列表、安全与隐私、社区支持与免责声明，并与英文版互相链接。实现细节见 `ARCHITECTURE.md`。 | — |
| `assets/` | Asset | Preview screenshots referenced in repository documentation. | — |
| `install.ps1` | Script | Windows one-line installer: downloads and installs the per-user NSIS installer from Releases or builds from source with `-Build`. | — |
| `install.sh` | Script | macOS one-line installer: downloads and installs the prebuilt app bundle to `/Applications` by default, or builds from source with `--build`. | — |
| `pyproject.toml` | Config | Python project configuration: declared product version, Python version floor, `ruff`, and `mypy` rules. | — |
| `uv.lock` | Config | Locked `uv` metadata for the Python project, carrying the same declared product version. | — |
| `agylib/` | Submodule | `agylib` — Python core (stdlib-only): cross-platform credential slot & quotas, per-account model catalogs, session supervision & rotation, hooks, and CLI core. | [_ARCH.md](agylib/_ARCH.md) |
| `bin/` | Submodule | `bin` — CLI entrypoints: puts repo root on `sys.path` and dispatches into `agylib`; `agy-core` is bundled inside the desktop app. | [_ARCH.md](bin/_ARCH.md) |
| `desktop/` | Submodule | `desktop` — Tauri v2 desktop app: React frontend (`src`) communicating via Tauri commands/events with the Rust shell (`src-tauri`), which drives `agy-core`. | [_ARCH.md](desktop/_ARCH.md) |
| `native/` | Submodule | `native/agy-hook` — Standalone Rust multi-call binary for fast `Stop`/`PreInvocation` hooks and Windows OAuth browser stubbing. | [_ARCH.md](native/agy-hook/src/_ARCH.md) |
| `scripts/` | Submodule | `scripts` — Build helpers: `fetch-win-python.ps1` stages trimmed portable CPython for Windows NSIS bundles; `check_versions.py` verifies that every version declaration agrees and matches the release tag. | [_ARCH.md](scripts/_ARCH.md) |
| `tests/` | Submodule | `tests` — Python test suite: `unittest` coverage for unit, process, scripted fake-`agy` supervisor, and real-fixture golden tests. | [_ARCH.md](tests/_ARCH.md) |

## Module Dependencies

- Notes: The root contains no source modules directly; cross-module dependency directions are documented in [ARCHITECTURE.md](ARCHITECTURE.md).
