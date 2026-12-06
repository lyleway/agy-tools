"""What is known about agy's releases: the installed version, the newest one, and who updates."""

from __future__ import annotations

import contextlib
import http.server
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import unittest
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from unittest import mock

from agylib import _platform, agy_release
from agylib.agy_release import (
    NO_AUTO_UPDATE_ENV,
    Version,
    auto_update_enabled,
    installed_version,
    latest_version,
    parse_version,
)
from tests.support import FAKE_VERSION_AGY
from tests.tmpdir import TempDirTestCase

# Every route a stand-in manifest server knows: path -> (status, body, extra headers).
Routes = Mapping[str, tuple[int, bytes, Mapping[str, str]]]
CURL = _platform.curl_binary()
needs_curl = unittest.skipUnless(
    Path(CURL).is_file() or shutil.which(CURL), "needs the system's curl"
)
MANIFEST = json.dumps(
    {"version": "1.5.26", "url": "https://example.test/agy.tar.gz", "sha512": "00"}
).encode()


class VersionTest(unittest.TestCase):
    def test_a_release_number_is_read_as_it_stands(self) -> None:
        for text in ("1.5.25", " 1.5.25\n", "v1.5.25", "\t1.5.25\r\n"):
            with self.subTest(text=text):
                self.assertEqual(parse_version(text), Version(1, 5, 25))

    def test_anything_else_is_not_a_version(self) -> None:
        for text in (
            "",
            "1.5",
            "1.5.25-rc1",
            "agy 1.5.25",
            "1.5.x",
            "1.5.25.1",
            "1,5,25",
            "-1.5.2",
        ):
            with self.subTest(text=text):
                self.assertIsNone(parse_version(text))

    def test_versions_compare_by_number_not_by_text(self) -> None:
        self.assertGreater(Version(1, 5, 100), Version(1, 5, 25))
        self.assertGreater(Version(1, 10, 0), Version(1, 9, 9))
        self.assertGreater(Version(2, 0, 0), Version(1, 99, 99))
        self.assertGreaterEqual(Version(1, 5, 25), Version(1, 5, 25))

    def test_a_version_prints_as_its_release_number(self) -> None:
        self.assertEqual(str(Version(1, 5, 25)), "1.5.25")
        self.assertEqual(f"agy {Version(1, 5, 26)}", "agy 1.5.26")


def _unchanged(base: Mapping[str, str]) -> dict[str, str]:
    return dict(base)


class AutoUpdateTest(unittest.TestCase):
    def enabled(
        self,
        value: str | None,
        spawn_env: Callable[[Mapping[str, str]], dict[str, str]] = _unchanged,
    ) -> bool:
        """What `auto_update_enabled` says when the environment holds `value` for the switch."""
        with mock.patch.dict(os.environ):
            os.environ.pop(NO_AUTO_UPDATE_ENV, None)
            if value is not None:
                os.environ[NO_AUTO_UPDATE_ENV] = value
            with mock.patch.object(_platform, "agy_spawn_env", spawn_env):
                return auto_update_enabled()

    def test_agy_updates_itself_unless_it_is_told_not_to(self) -> None:
        for value in (None, "", "0", "false", "False", " FALSE ", "f"):
            with self.subTest(value=value):
                self.assertTrue(self.enabled(value))

    def test_any_other_setting_counts_as_off(self) -> None:
        # A setting that is not plainly "off" must not promise an update nobody will do.
        for value in ("true", "TRUE", "1", "yes", "on", "anything"):
            with self.subTest(value=value):
                self.assertFalse(self.enabled(value))

    def test_the_setting_is_read_as_agy_will_see_it(self) -> None:
        # Windows starts agy with updating off unless the user said otherwise.
        def windows_like(base: Mapping[str, str]) -> dict[str, str]:
            return {NO_AUTO_UPDATE_ENV: "true", **base}

        self.assertFalse(self.enabled(None, windows_like))
        self.assertTrue(self.enabled("false", windows_like))


class InstalledVersionTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.record = self.tmp / "record.json"

    def ask(self, text: str = "1.5.25", mode: str = "print", **env: str) -> Version | None:
        scripted = {
            "FAKE_VERSION_MODE": mode,
            "FAKE_VERSION_TEXT": text,
            "FAKE_VERSION_RECORD": str(self.record),
            **env,
        }
        with mock.patch.dict(os.environ, scripted):
            return installed_version(FAKE_VERSION_AGY)

    def test_the_version_agy_prints_is_the_installed_one(self) -> None:
        self.assertEqual(self.ask("1.5.25"), Version(1, 5, 25))

    def test_agy_is_asked_for_its_version_and_nothing_else(self) -> None:
        self.ask()
        self.assertEqual(json.loads(self.record.read_text(encoding="utf-8"))["argv"], ["--version"])

    def test_asking_never_starts_the_update_agy_runs_as_it_starts(self) -> None:
        self.ask(**{NO_AUTO_UPDATE_ENV: "false"})
        asked = json.loads(self.record.read_text(encoding="utf-8"))
        self.assertEqual(asked["no_update"], "true")

    def test_a_version_that_cannot_be_read_is_unknown(self) -> None:
        for text in ("", "not a version", "1.5", "agy 1.5.25"):
            with self.subTest(text=text):
                self.assertIsNone(self.ask(text))

    def test_an_agy_that_fails_is_unknown_whatever_it_printed(self) -> None:
        self.assertIsNone(self.ask("1.5.25", mode="fail"))

    def test_an_agy_that_hangs_is_unknown(self) -> None:
        with mock.patch.object(agy_release, "_VERSION_SECONDS", 0.5):
            self.assertIsNone(self.ask(mode="hang"))

    def test_an_agy_that_is_not_there_is_unknown(self) -> None:
        self.assertIsNone(installed_version(self.tmp / "no-agy"))


class ManifestNameTest(unittest.TestCase):
    def name_on(self, system: str, machine: str) -> str | None:
        with (
            mock.patch.object(sys, "platform", system),
            mock.patch.object(platform, "machine", return_value=machine),
        ):
            return agy_release._manifest_name()

    def test_each_platform_agy_ships_for_has_its_manifest(self) -> None:
        for system, machine, expected in (
            ("darwin", "arm64", "darwin_arm64"),
            ("darwin", "x86_64", "darwin_amd64"),
            ("win32", "AMD64", "windows_amd64"),
            ("linux", "x86_64", "linux_amd64"),
            ("linux", "aarch64", "linux_arm64"),
        ):
            with self.subTest(system=system, machine=machine):
                self.assertEqual(self.name_on(system, machine), expected)

    def test_a_platform_agy_does_not_ship_for_has_none(self) -> None:
        self.assertIsNone(self.name_on("freebsd13", "x86_64"))
        self.assertIsNone(self.name_on("darwin", "riscv64"))

    def test_the_address_is_one_https_file_per_platform(self) -> None:
        url = agy_release._MANIFEST_URL.format(name="darwin_arm64")
        self.assertTrue(url.startswith("https://"))
        self.assertTrue(url.endswith("/manifests/darwin_arm64.json"))


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, routes: Routes) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.routes = routes

    def handle_error(self, request: object, client_address: object) -> None:
        """A client that hangs up on a stand-in server (curl refusing a body) is not news."""


class _Handler(http.server.BaseHTTPRequestHandler):
    server: _Server

    def do_GET(self) -> None:
        status, body, headers = self.server.routes.get(self.path, (404, b"", {}))
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """A stand-in server has nothing to say about its requests."""


@contextlib.contextmanager
def serving(routes: Routes) -> Iterator[str]:
    """The base address of a local server that answers `routes`; ends with the block."""
    server = _Server(routes)
    # A short poll interval keeps `shutdown()` from waiting half a second for every server.
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


MANIFEST_PATH = "/manifests/test_machine.json"


def answering(body: bytes, status: int = 200, headers: Mapping[str, str] | None = None) -> Routes:
    """Routes where only the manifest of the test machine is served, as given."""
    return {MANIFEST_PATH: (status, body, headers or {})}


@needs_curl
class LatestVersionTest(unittest.TestCase):
    def setUp(self) -> None:
        # curl would send even this machine through the user's proxy without these.
        environment = mock.patch.dict(
            os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        )
        environment.start()
        self.addCleanup(environment.stop)
        name = mock.patch.object(agy_release, "_manifest_name", return_value="test_machine")
        name.start()
        self.addCleanup(name.stop)

    def latest(self, routes: Routes) -> Version | None:
        with serving(routes) as base:
            address = f"{base}/manifests/{{name}}.json"
            with mock.patch.object(agy_release, "_MANIFEST_URL", address):
                return latest_version()

    def test_the_version_the_manifest_names_is_the_newest(self) -> None:
        self.assertEqual(self.latest(answering(MANIFEST)), Version(1, 5, 26))

    def test_the_manifest_of_this_machine_is_the_one_asked_for(self) -> None:
        other: Routes = {"/manifests/other_machine.json": (200, MANIFEST, {})}
        self.assertIsNone(self.latest(other))

    def test_a_manifest_that_is_not_there_leaves_the_newest_unknown(self) -> None:
        self.assertIsNone(self.latest({}))

    def test_a_server_that_fails_leaves_the_newest_unknown(self) -> None:
        # Even an error page that happens to carry a manifest's body is no answer.
        for status in (404, 500, 503):
            with self.subTest(status=status):
                self.assertIsNone(self.latest(answering(MANIFEST, status=status)))

    def test_a_manifest_that_is_not_what_it_was_leaves_the_newest_unknown(self) -> None:
        for body in (
            b"<html>moved</html>",
            b"[]",
            b'"1.5.26"',
            b"{}",
            b'{"version": 1526}',
            b'{"version": "latest"}',
            b'{"version": "1.5"}',
            b"",
        ):
            with self.subTest(body=body):
                self.assertIsNone(self.latest(answering(body)))

    def test_a_body_far_bigger_than_a_manifest_is_refused(self) -> None:
        padded = MANIFEST + b" " * (agy_release._MANIFEST_MAX_BYTES + 10)
        self.assertIsNone(self.latest(answering(padded)))

    def test_a_redirect_to_a_plain_http_address_is_refused(self) -> None:
        with serving(answering(MANIFEST)) as target:
            moved = answering(b"", status=302, headers={"Location": f"{target}{MANIFEST_PATH}"})
            self.assertIsNone(self.latest(moved))

    def test_a_server_that_is_down_leaves_the_newest_unknown(self) -> None:
        with serving({}) as base:
            address = f"{base}/manifests/{{name}}.json"
        with mock.patch.object(agy_release, "_MANIFEST_URL", address):
            self.assertIsNone(latest_version())

    def test_no_curl_leaves_the_newest_unknown(self) -> None:
        with (
            mock.patch.object(_platform, "curl_binary", return_value=str(Path("/no/such/curl"))),
            mock.patch.object(subprocess, "run", wraps=subprocess.run) as run,
        ):
            self.assertIsNone(latest_version())
        run.assert_called_once()

    def test_a_platform_without_a_manifest_never_goes_to_the_network(self) -> None:
        with (
            mock.patch.object(agy_release, "_manifest_name", return_value=None),
            mock.patch.object(agy_release, "_fetch") as fetch,
        ):
            self.assertIsNone(latest_version())
        fetch.assert_not_called()

    def test_a_request_that_never_ends_leaves_the_newest_unknown(self) -> None:
        hung = subprocess.TimeoutExpired(cmd="curl", timeout=1)
        with mock.patch.object(subprocess, "run", side_effect=hung):
            self.assertIsNone(latest_version())


if __name__ == "__main__":
    unittest.main()
