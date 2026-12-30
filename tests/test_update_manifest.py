"""The release workflow publishes latest.json, the update manifest the desktop app reads."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts import make_update_manifest

ROOT = Path(__file__).resolve().parents[1]


class UpdateManifestTest(unittest.TestCase):
    def test_manifest_lists_the_version_and_sha256_of_every_platform_asset(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            assets: dict[str, Path] = {}
            for name in make_update_manifest.REQUIRED_ASSETS:
                path = folder / name
                path.write_bytes(name.encode())
                assets[name] = path

            manifest = make_update_manifest.build_manifest("v1.2.3", assets)

        self.assertEqual(manifest["version"], "1.2.3")
        self.assertEqual(set(manifest["assets"]), set(make_update_manifest.REQUIRED_ASSETS))
        for name, entry in manifest["assets"].items():
            with self.subTest(asset=name):
                self.assertEqual(
                    entry["url"],
                    f"https://github.com/lyleway/agy-tools/releases/download/v1.2.3/{name}",
                )
                self.assertEqual(entry["sha256"], hashlib.sha256(name.encode()).hexdigest())

    def test_manifest_refuses_a_release_missing_a_platform_asset(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            assets: dict[str, Path] = {}
            for name in make_update_manifest.REQUIRED_ASSETS[:-1]:
                path = folder / name
                path.write_bytes(b"x")
                assets[name] = path
            with self.assertRaisesRegex(ValueError, "Windows-x64-setup.exe"):
                make_update_manifest.build_manifest("1.2.3", assets)

    def test_writes_the_manifest_file(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            paths: list[Path] = []
            for name in make_update_manifest.REQUIRED_ASSETS:
                path = folder / name
                path.write_bytes(name.encode())
                paths.append(path)
            output = folder / "latest.json"
            status = make_update_manifest.main(
                ["--version", "1.2.3", "--output", str(output), *map(str, paths)]
            )
            written = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(status, 0)
        self.assertEqual(written["version"], "1.2.3")
        self.assertEqual(len(written["assets"]), 3)

    def test_release_workflow_generates_and_uploads_the_manifest(self) -> None:
        workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/make_update_manifest.py", workflow)
        self.assertRegex(workflow, r"gh release create[^\n]*latest\.json")


if __name__ == "__main__":
    unittest.main()
