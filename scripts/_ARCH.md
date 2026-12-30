# scripts — Build and Release Helpers

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Parent Module: [agy-tools Root](../_ARCH.md)

## Overview

Helpers that the Windows build and the release workflow call; the app never runs them.
`fetch-win-python.ps1` stages the portable Python that the Windows installer bundles, `check_versions.py` stops a release whose version declarations disagree, and `make_update_manifest.py` writes the `latest.json` update manifest with each installer's URL and SHA-256.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `check_versions.py` | Script | Reads the version declared by `pyproject.toml`, `uv.lock`, the hook crate, `desktop/package.json`, `tauri.conf.json` and the shell crate with its lock, prints them, and exits 1 when they disagree or when a release tag given as the argument is not `v` plus that version. | ✅ |
| `fetch-win-python.ps1` | Script | Stages a trimmed portable CPython 3.12 (python-build-standalone, SHA-256 checked, GUI, test and packaging modules removed, smoke-tested) into `desktop/src-tauri/build/win-python` for the Windows installer; does nothing when it is already staged. | — |
| `make_agy_bar_fixtures.py` | Script | Regenerates `tests/fixtures/agy_bar/v1.5.7/<scenario>/` by running the other tool's own installer (1.5.7; the package from npm, Node) in a private home folder for each scenario (plain, customized, custom `agy`, bash profile, vault with file and keychain logins) and keeping the files it leaves, the home folder written as `{HOME}`; run by hand when a new version of the other tool is to be supported. | ✅ |
| `make_update_manifest.py` | Script | Writes `latest.json` for a release: the version plus HTTPS download URLs and SHA-256 digests for the macOS arm64/x64 archives and the Windows x64 setup; fails when a required asset is missing. | ✅ |

## Module Dependencies

- Depends on: None
- Used by: [`tests`](../tests/_ARCH.md)
- Notes: `check_versions.py` runs in the release workflow (`.github/workflows/release.yml`); `make_update_manifest.py` runs in its draft job and uploads `latest.json` with the installers; `fetch-win-python.ps1` runs in the Windows build of the release workflow and in `install.ps1 -Build`.
- External libraries: None (Python standard library only; `curl.exe` and `tar.exe` for the PowerShell helper)
