"""Every process that talks to the internet starts with the user's proxy in its environment."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from pathlib import Path
from unittest import mock

from agylib import _platform, agy_release, cli_auto, probe, proxy
from agylib.accounts import AccountStore
from agylib.add_account import AccountAdder
from agylib.agy_process import AgyProcess
from agylib.proxy import ProxySetting, save
from agylib.supervisor_settings import Settings
from tests.support import FAKE_AGY, FileKeychain
from tests.tmpdir import TempDirTestCase

PROXY = "http://127.0.0.1:7897"
KEYS = ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")


class StopLaunchError(Exception):
    """Raised by a stand-in to end a start-up right where the environment was handed over."""


class ProxyWiringTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        setting = self.tmp / "proxy.json"
        save(setting, ProxySetting("manual", PROXY))
        for patch in (
            mock.patch.object(proxy, "PROXY_FILE", setting),
            mock.patch.object(probe, "PROBE_BIN_DIR", self.tmp / "probe-bin"),
            mock.patch.dict(os.environ),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        for key in KEYS:
            os.environ.pop(key, None)

    def assert_proxied(self, env: Mapping[str, str]) -> None:
        for key in KEYS:
            self.assertEqual(env[key], PROXY, key)
        self.assertIn("127.0.0.1", env["NO_PROXY"].split(","))

    def test_a_supervised_session_starts_agy_with_the_proxy(self) -> None:
        agy = AgyProcess(FAKE_AGY, self.tmp / "events", Settings())
        with mock.patch.object(subprocess, "Popen") as popen:
            agy.spawn(["--model", "m"])
        self.assert_proxied(popen.call_args.kwargs["env"])

    def test_an_unsupervised_session_execs_agy_with_the_proxy(self) -> None:
        with (
            mock.patch.object(_platform, "exec_or_run") as run,
            mock.patch.object(cli_auto, "AGY_BIN", FAKE_AGY),
            self.assertRaises(SystemExit),
        ):
            run.side_effect = OSError("stop here")
            cli_auto._exec_agy(["-p", "hello"])
        self.assert_proxied(run.call_args.args[2])

    def test_a_quota_probe_runs_agy_with_the_proxy(self) -> None:
        with (
            mock.patch.object(probe, "AGY_BIN", FAKE_AGY),
            mock.patch.object(subprocess, "Popen", side_effect=StopLaunchError) as popen,
            self.assertRaises(StopLaunchError),
        ):
            probe.run_agy(self.tmp / "home", ["usage"], 5.0)
        self.assert_proxied(popen.call_args.kwargs["env"])

    def test_adding_an_account_signs_in_through_the_proxy(self) -> None:
        store = AccountStore(FileKeychain(self.tmp / "keychain.json"), self.tmp / "slot.lock")
        adder = AccountAdder(
            store,
            lambda _event: None,
            command_fd=-1,
            agy_bin=FAKE_AGY,
            accounts_file=self.tmp / "accounts.txt",
        )
        with (
            mock.patch.object(_platform, "spawn_pty", side_effect=StopLaunchError) as spawn,
            self.assertRaises(StopLaunchError),
        ):
            adder.run()
        self.assert_proxied(spawn.call_args.args[2])

    def test_the_newest_agy_version_is_asked_for_through_the_proxy(self) -> None:
        done = subprocess.CompletedProcess([], 0, stdout=b"{}", stderr=b"")
        with mock.patch.object(subprocess, "run", return_value=done) as run:
            agy_release._fetch("https://example.invalid/manifest.json")
        self.assert_proxied(run.call_args.kwargs["env"])

    def test_asking_agy_for_its_version_needs_no_proxy(self) -> None:
        done = subprocess.CompletedProcess([], 0, stdout=b"1.0.0", stderr=b"")
        with mock.patch.object(subprocess, "run", return_value=done) as run:
            agy_release.installed_version(Path(FAKE_AGY))
        self.assertNotIn("HTTPS_PROXY", run.call_args.kwargs["env"])
