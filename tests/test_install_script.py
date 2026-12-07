"""`install.sh --build` turns away a pnpm too old for the lockfile before it builds anything."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from tests.tmpdir import TempDirTestCase

INSTALL_SCRIPT = Path(__file__).resolve().parents[1] / "install.sh"


def _stub(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@unittest.skipUnless(sys.platform == "darwin", "install.sh supports macOS only")
class BuildPnpmCheckTest(TempDirTestCase):
    """Runs the real script against stubs that fail the moment they are asked to do real work.

    The script then ends at the first build step it reaches, long before the point where it
    would replace the installed app. The stubs and the system tools are all that `PATH` holds,
    so no real pnpm or cargo can run.
    """

    def setUp(self) -> None:
        super().setUp()
        self.calls = self.tmp / "calls"
        self.stubs = self.tmp / "bin"
        self.stubs.mkdir()
        _stub(self.stubs / "python3", f'exec "{sys.executable}" "$@"')
        _stub(
            self.stubs / "cargo",
            f'[ "$*" = "tauri --version" ] && exit 0\necho "cargo $*" >> "{self.calls}"\nexit 1',
        )

    def _build_with_pnpm(self, version: str) -> subprocess.CompletedProcess[str]:
        _stub(
            self.stubs / "pnpm",
            f'[ "$1" = "--version" ] && {{ echo {version}; exit 0; }}\n'
            f'echo "pnpm $*" >> "{self.calls}"\nexit 1',
        )
        env = {
            "PATH": f"{self.stubs}:/usr/bin:/bin",
            "HOME": str(self.tmp),
            "TMPDIR": str(self.tmp),
        }
        return subprocess.run(
            ["bash", str(INSTALL_SCRIPT), "--build"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def _calls(self) -> list[str]:
        return self.calls.read_text(encoding="utf-8").splitlines() if self.calls.exists() else []

    def test_a_pnpm_older_than_9_is_refused_before_anything_is_built(self) -> None:
        for version in ("7.17.1", "8.15.9"):
            with self.subTest(version=version):
                done = self._build_with_pnpm(version)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(
                    f"pnpm 9 or newer is required for --build (found {version})", done.stderr
                )
                self.assertEqual(self._calls(), [])

    def test_pnpm_9_and_newer_go_on_to_install_the_dependencies(self) -> None:
        for version in ("9.0.0", "11.1.1"):
            with self.subTest(version=version):
                self.calls.unlink(missing_ok=True)
                done = self._build_with_pnpm(version)
                self.assertNotIn("pnpm 9 or newer", done.stderr)
                self.assertEqual(self._calls(), ["pnpm install --frozen-lockfile"])
