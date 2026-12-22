"""Each release asset is published under the name the install scripts and the updater ask for."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_WORKFLOW = ".github/workflows/release.yml"
UPDATER = "desktop/src-tauri/src/release.rs"


def _declared(pattern: str, relative: str) -> str:
    """What `relative` declares: the first group of the one place that matches `pattern`."""
    text = (ROOT / relative).read_text(encoding="utf-8")
    found: list[str] = re.findall(pattern, text, re.MULTILINE)
    if len(found) != 1:
        raise AssertionError(f"{relative} has {len(found)} matches of {pattern!r}, not 1")
    return found[0]


def _published() -> dict[str, str]:
    """The asset name the workflow uploads for each platform."""
    text = (ROOT / RELEASE_WORKFLOW).read_text(encoding="utf-8")
    archive = _declared(r"^\s+ARCHIVE: (.+)$", RELEASE_WORKFLOW)
    arches: list[str] = re.findall(r"^\s+- arch: (\S+)$", text, re.MULTILINE)
    published = {f"macos-{arch}": archive.replace("${{ matrix.arch }}", arch) for arch in arches}
    published["windows-x64"] = _declared(r"^\s+SETUP: (\S+)$", RELEASE_WORKFLOW)
    return published


class ReleaseAssetNamesTest(unittest.TestCase):
    def test_every_platform_is_published_under_the_name_that_asks_for_it(self) -> None:
        asked_for = {
            "macos-arm64": {
                _declared(r'arm64\) ASSET_NAME="([^"]+)"', "install.sh"),
                _declared(r'\("macos", "aarch64"\) => Some\("([^"]+)"\)', UPDATER),
            },
            "macos-x64": {
                _declared(r'x86_64\) ASSET_NAME="([^"]+)"', "install.sh"),
                _declared(r'\("macos", "x86_64"\) => Some\("([^"]+)"\)', UPDATER),
            },
            "windows-x64": {
                _declared(r'^\$AssetName = "([^"]+)"', "install.ps1"),
                _declared(r'\("windows", "x86_64"\) => Some\("([^"]+)"\)', UPDATER),
            },
        }
        published = _published()
        self.assertEqual(set(published), set(asked_for))
        for platform, names in asked_for.items():
            with self.subTest(platform=platform):
                self.assertEqual({published[platform]}, names)

    def test_install_ps1_reads_the_same_from_a_file_and_from_downloaded_text(self) -> None:
        """Windows PowerShell reads a file in the system code page unless it opens with a byte
        order mark, and the one-line install runs text it downloaded: plain ASCII reads alike."""
        self.assertTrue((ROOT / "install.ps1").read_bytes().isascii())
