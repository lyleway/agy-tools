#!/usr/bin/env python3
"""Checks that every file declaring the product's version agrees, and that a release tag matches.

The in-app updater compares the Rust crate's version with the latest release, so a release whose
files disagree would offer the same update forever.

Usage: check_versions.py [vX.Y.Z]

[INPUT] 无项目内依赖
[OUTPUT]
- declared_versions: 各声明版本号的文件及其版本
- main: 版本一致性检查入口；声明不一致或与发布标签不符时退出码为 1
[POS] 发布版本校验。核对 pyproject.toml、uv.lock、原生钩子与桌面应用各清单里声明的产品版本是否一致，
      发布时再核对它与版本标签。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _search(pattern: str, path: str) -> str:
    found = re.search(pattern, _read(path), re.MULTILINE)
    if found is None:
        raise ValueError(f"{path}: no version found")
    return found.group(1)


def _json_version(path: str) -> str:
    return str(json.loads(_read(path))["version"])


def _manifest_version(path: str) -> str:
    # The first `version = "..."` is the package's own in both Cargo.toml and pyproject.toml.
    return _search(r'^version = "([^"]+)"', path)


def _locked_version(path: str, package: str) -> str:
    return _search(rf'^name = "{re.escape(package)}"\nversion = "([^"]+)"', path)


def declared_versions() -> dict[str, str]:
    """The version each file declares, keyed by its path from the repository root."""
    return {
        "pyproject.toml": _manifest_version("pyproject.toml"),
        "uv.lock": _locked_version("uv.lock", "agy-tools"),
        "native/agy-hook/Cargo.toml": _manifest_version("native/agy-hook/Cargo.toml"),
        "desktop/package.json": _json_version("desktop/package.json"),
        "desktop/src-tauri/tauri.conf.json": _json_version("desktop/src-tauri/tauri.conf.json"),
        "desktop/src-tauri/Cargo.toml": _manifest_version("desktop/src-tauri/Cargo.toml"),
        "desktop/src-tauri/Cargo.lock": _locked_version(
            "desktop/src-tauri/Cargo.lock", "agy-manager"
        ),
    }


def main(argv: list[str]) -> int:
    versions = declared_versions()
    for path, found in versions.items():
        print(f"{found:>10}  {path}")
    distinct = set(versions.values())
    if len(distinct) != 1:
        print("error: the version declarations disagree", file=sys.stderr)
        return 1
    (version,) = distinct
    if argv and argv[0] != f"v{version}":
        print(f"error: tag {argv[0]} does not match the declared version", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
