"""The desktop launcher resolves an installed executable on Windows."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agylib._platform import win32_app
from agylib.errors import UserFacingError


@unittest.skipUnless(sys.platform == "win32", "Windows desktop launcher")
class WindowsAppTest(unittest.TestCase):
    def test_detects_and_opens_the_normal_per_user_installation(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            application = Path(root) / "Programs" / "Antigravity" / "Antigravity.exe"
            application.parent.mkdir(parents=True)
            application.touch()
            with (
                patch.dict("os.environ", {"LOCALAPPDATA": root}, clear=True),
                patch.object(win32_app, "_registered_locations", return_value=()),
                patch("os.startfile") as startfile,
            ):
                self.assertEqual(win32_app.installed_app(), application)
                win32_app.open_app()
            startfile.assert_called_once_with(str(application), "open", cwd=str(application.parent))

    def test_does_not_open_a_relative_or_unrelated_executable(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            other = Path(root) / "different.exe"
            other.touch()
            with (
                patch.object(win32_app, "_usual_locations", return_value=()),
                patch.object(
                    win32_app,
                    "_registered_locations",
                    return_value=(Path("Antigravity.exe"), other),
                ),
                patch("os.startfile") as startfile,
                self.assertRaisesRegex(UserFacingError, "没有找到 Antigravity"),
            ):
                win32_app.open_app()
            startfile.assert_not_called()
