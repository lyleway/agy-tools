"""The curl that fetches agy's release manifest, on each platform."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

from agylib import _platform
from tests.tmpdir import TempDirTestCase


@unittest.skipIf(sys.platform == "win32", "the POSIX backend")
class PosixCurlTest(unittest.TestCase):
    def test_it_is_the_one_the_system_ships_whatever_the_search_path_holds(self) -> None:
        from agylib._platform import darwin

        with mock.patch.dict(os.environ, {"PATH": "/nowhere"}):
            self.assertEqual(darwin.curl_binary(), "/usr/bin/curl")

    def test_the_facade_hands_out_the_backend_of_this_machine(self) -> None:
        self.assertEqual(_platform.curl_binary(), "/usr/bin/curl")


@unittest.skipUnless(sys.platform == "win32", "the Windows backend")
class WindowsCurlTest(TempDirTestCase):
    def curl_with(self, **env: str) -> str:
        from agylib._platform import win32

        with mock.patch.dict(os.environ):
            for name in ("SYSTEMROOT", "WINDIR"):
                os.environ.pop(name, None)
            os.environ.update(env)
            return win32.curl_binary()

    def install_curl(self) -> str:
        curl = self.tmp / "System32" / "curl.exe"
        curl.parent.mkdir()
        curl.write_bytes(b"")
        return str(curl)

    def test_it_is_the_one_in_system32_when_there_is_one(self) -> None:
        curl = self.install_curl()
        self.assertEqual(self.curl_with(SYSTEMROOT=str(self.tmp)), curl)

    def test_windir_stands_in_for_a_missing_systemroot(self) -> None:
        curl = self.install_curl()
        self.assertEqual(self.curl_with(WINDIR=str(self.tmp)), curl)

    def test_it_is_looked_up_on_the_search_path_when_system32_has_none(self) -> None:
        self.assertEqual(self.curl_with(SYSTEMROOT=str(self.tmp)), "curl.exe")

    def test_it_is_looked_up_on_the_search_path_when_the_windows_folder_is_unknown(self) -> None:
        self.assertEqual(self.curl_with(), "curl.exe")


if __name__ == "__main__":
    unittest.main()
