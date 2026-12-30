#!/usr/bin/env python3
"""Writes latest.json, the update manifest the desktop app reads from the latest release.

The manifest lists the version and, for every published installer, its HTTPS download URL and
SHA-256 digest. The in-app updater reads this single file, then downloads and verifies the asset of
the running platform before it installs anything.

[INPUT]
- version, the release assets (macOS arm64/x64 archives and the Windows x64 setup)
[OUTPUT]
- latest.json: `{"version": "X.Y.Z", "assets": {"<asset>": {"url": "…", "sha256": "…"}}}`
[POS] 更新清单生成。计算各平台安装包的 SHA-256 并写出更新应用读取的 latest.json。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import TypedDict

REPOSITORY = "lyleway/agy-tools"
REQUIRED_ASSETS = (
    "Agy-Manager-macOS-arm64.tar.gz",
    "Agy-Manager-macOS-x64.tar.gz",
    "Agy-Manager-Windows-x64-setup.exe",
)


class AssetEntry(TypedDict):
    url: str
    sha256: str


class Manifest(TypedDict):
    version: str
    assets: dict[str, AssetEntry]


def sha256_of(path: Path) -> str:
    """The lowercase hexadecimal SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(version: str, assets: dict[str, Path], repository: str = REPOSITORY) -> Manifest:
    """The manifest for `version` from the given asset paths keyed by asset file name."""
    normalized = version.strip().removeprefix("v")
    if not normalized:
        raise ValueError("the version must not be empty")
    missing = sorted(set(REQUIRED_ASSETS) - set(assets))
    if missing:
        raise ValueError(f"missing release assets: {', '.join(missing)}")
    entries: dict[str, AssetEntry] = {}
    for name in sorted(assets):
        path = assets[name]
        if not path.is_file():
            raise ValueError(f"release asset not found: {path}")
        entries[name] = {
            "url": f"https://github.com/{repository}/releases/download/v{normalized}/{name}",
            "sha256": sha256_of(path),
        }
    return {"version": normalized, "assets": entries}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="release version, with or without v")
    parser.add_argument("--output", type=Path, required=True, help="path to write latest.json")
    parser.add_argument("--repository", default=REPOSITORY, help="GitHub owner/repository")
    parser.add_argument("assets", nargs="+", type=Path, help="downloaded release asset files")
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(
            args.version, {path.name: path for path in args.assets}, args.repository
        )
    except ValueError as error:
        parser.error(str(error))
    args.output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
