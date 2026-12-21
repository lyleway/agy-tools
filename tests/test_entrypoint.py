"""The `bin/agy-core` and `bin/agy-auto` scripts as they are run, and how the app bundles them."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from agylib.terminal_setup import COMMANDS
from tests.tmpdir import TempDirTestCase

BIN = Path(__file__).parent.parent / "bin"
SCRIPT = BIN / "agy-core"
AGY_AUTO = BIN / "agy-auto"
SYSTEM_PYTHON = "/usr/bin/python3"
SUPPORTED = (3, 10)


def run_script(
    python: str, *args: str, home: Path | None = None, script: Path = SCRIPT
) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
    if home is not None:
        env["HOME"] = str(home)
        env["USERPROFILE"] = str(home)
        env["LOCALAPPDATA"] = str(home / "AppData" / "Local")
    return subprocess.run(
        [python, str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=env,
    )


def python_version(python: str) -> tuple[int, int] | None:
    try:
        done = subprocess.run(
            [python, "-c", "import sys; print(*sys.version_info[:2])"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    major, minor = done.stdout.split()
    return int(major), int(minor)


class EntryPointTest(TempDirTestCase):
    def test_the_script_starts_and_explains_itself(self) -> None:
        done = run_script(sys.executable, "--help", home=self.tmp)
        self.assertEqual(done.returncode, 0)
        for command in ("accounts", "refresh", "add-account", "launch", "group"):
            self.assertIn(command, done.stdout)

    def test_bytecode_is_cached_in_the_user_cache_not_the_install_location(self) -> None:
        run_script(sys.executable, "--help", home=self.tmp)
        cache = self.tmp / ".cache/agy-tools/pycache"
        self.assertTrue(any(cache.rglob("*.pyc")), cache)

    @unittest.skipUnless(
        (python_version(SYSTEM_PYTHON) or SUPPORTED) < SUPPORTED,
        "no interpreter older than 3.10 on this machine",
    )
    def test_an_interpreter_that_is_too_old_gets_a_message_the_app_can_show(self) -> None:
        done = run_script(SYSTEM_PYTHON, "--help", home=self.tmp)
        self.assertEqual(done.returncode, 1)
        self.assertIn("Python 3.10", json.loads(done.stdout)["error"])
        self.assertEqual(done.stderr, "")


class AgyAutoEntryPointTest(TempDirTestCase):
    """`agy-auto` runs from inside the app bundle, which it must leave as it was shipped."""

    def test_bytecode_is_cached_in_the_user_cache_not_the_install_location(self) -> None:
        run_script(sys.executable, "--help", home=self.tmp, script=AGY_AUTO)
        cache = self.tmp / ".cache/agy-tools/pycache"
        self.assertTrue(any(cache.rglob("*.pyc")), cache)

    @unittest.skipUnless(
        (python_version(SYSTEM_PYTHON) or SUPPORTED) < SUPPORTED,
        "no interpreter older than 3.10 on this machine",
    )
    def test_an_interpreter_that_is_too_old_gets_a_message_not_a_traceback(self) -> None:
        done = run_script(SYSTEM_PYTHON, "--help", home=self.tmp, script=AGY_AUTO)
        self.assertEqual(done.returncode, 1)
        self.assertIn("Python 3.10", done.stderr)
        self.assertNotIn("Traceback", done.stderr)


class BundleLayoutTest(unittest.TestCase):
    """The app bundle ships `agylib` (with subpackages) and the scripts that are run from it."""

    def test_every_script_the_terminal_and_the_hooks_run_ships_beside_the_core(self) -> None:
        config = SCRIPT.parent.parent / "desktop/src-tauri/tauri.conf.json"
        resources = json.loads(config.read_text(encoding="utf-8"))["bundle"]["resources"]
        # The links the terminal setup makes, and the scripts the hooks call: `agy-auto` is where
        # a hook looks for the supervisor that answers a command typed into a session.
        for name in (*COMMANDS, "agy-auto-hook", "agy-auto-guard"):
            with self.subTest(name):
                self.assertEqual(resources.get(f"../../bin/{name}"), f"core/bin/{name}")
                self.assertTrue(os.access(BIN / name, os.X_OK))

    def test_the_package_has_no_subpackages_the_bundle_would_leave_out(self) -> None:
        config = SCRIPT.parent.parent / "desktop/src-tauri/tauri.conf.json"
        resources = json.loads(config.read_text(encoding="utf-8"))["bundle"]["resources"]
        nested = {
            path.name
            for path in SCRIPT.parent.parent.joinpath("agylib").iterdir()
            if path.is_dir() and path.name != "__pycache__"
        }
        covered = {subdir for subdir in nested if f"../../agylib/{subdir}/*.py" in resources}
        self.assertEqual(nested, covered)

    def test_the_bundle_configuration_ships_the_package_sources(self) -> None:
        config = SCRIPT.parent.parent / "desktop/src-tauri/tauri.conf.json"
        resources = json.loads(config.read_text(encoding="utf-8"))["bundle"]["resources"]
        self.assertEqual(resources.get("../../agylib/*.py"), "core/agylib/")
        self.assertEqual(resources.get("../../agylib/_platform/*.py"), "core/agylib/_platform/")


if __name__ == "__main__":
    unittest.main()
