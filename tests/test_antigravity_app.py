"""The Antigravity app on macOS: finding all of its processes, asking them to end, opening it."""

from __future__ import annotations

import plistlib
import signal
import subprocess
import sys
import time
import unittest
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Literal

from agylib._platform.darwin_app import BUNDLE_ID, MacAntigravityApp
from tests.support import kill_quietly, process_exists, survivors
from tests.tmpdir import TempDirTestCase

MAIN = "Contents/MacOS/Antigravity"
HELPER = "Contents/Frameworks/Antigravity Helper (Renderer).app/Contents/MacOS/Antigravity Helper"
LANGUAGE_SERVER = "Contents/Resources/bin/language_server"
IGNORES_TERMINATION = "trap '' TERM; echo ready; while :; do sleep 1; done"
NOT_ON_WINDOWS = unittest.skipIf(sys.platform == "win32", "the macOS backend")


def make_bundle(root: Path, name: str, bundle_id: str) -> Path:
    bundle = root / f"{name}.app"
    (bundle / "Contents").mkdir(parents=True)
    with (bundle / "Contents" / "Info.plist").open("wb") as handle:
        plistlib.dump({"CFBundleIdentifier": bundle_id}, handle)
    return bundle


def ps_line(pid: int, command: str) -> str:
    return f"{pid:>6} {command}"


class FakeSystem:
    """`ps` and `open` as scripts; each `ps` answers with the next listing, the last one repeats."""

    def __init__(self, *listings: str) -> None:
        self.listings = list(listings) or [""]
        self.ps_code = 0
        self.open_code = 0
        # What the system lookup of the installed app answers: its path, or nothing.
        self.lookup_output = ""
        self.lookup_code = 0
        self.timed_out = False
        self.commands: list[list[str]] = []

    def __call__(
        self,
        args: list[str],
        /,
        *,
        capture_output: bool,
        text: Literal[True],
        check: bool,
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        self.commands.append(args)
        if self.timed_out:
            raise subprocess.TimeoutExpired(args, timeout or 0)
        if args[0] == "ps":
            listing = self.listings.pop(0) if len(self.listings) > 1 else self.listings[0]
            return subprocess.CompletedProcess(
                args, self.ps_code, listing, "ps failed" if self.ps_code else ""
            )
        if args[0] == "osascript":
            return subprocess.CompletedProcess(
                args,
                self.lookup_code,
                self.lookup_output,
                "no scripting" if self.lookup_code else "",
            )
        return subprocess.CompletedProcess(
            args, self.open_code, "", "no such app" if self.open_code else ""
        )


@NOT_ON_WINDOWS
class ProcessSetTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.app_bundle = make_bundle(self.tmp, "Antigravity", BUNDLE_ID)
        self.other_bundle = make_bundle(self.tmp, "Other", "com.example.other")
        self.signals: list[tuple[int, int]] = []
        self.system = FakeSystem()

    def app(self, *listings: str, timeout_error: bool = False) -> MacAntigravityApp:
        self.system = FakeSystem(*listings)
        self.system.timed_out = timeout_error
        return MacAntigravityApp(
            run_cmd=self.system,
            send_signal=lambda pid, signum: self.signals.append((pid, signum)),
            app_folders=[self.tmp / "Applications"],
        )

    def listing(self, *lines: str) -> str:
        return "\n".join(lines)

    def full_set(self) -> str:
        bundle = self.app_bundle
        return self.listing(
            ps_line(10, f"{bundle}/{MAIN}"),
            ps_line(11, f"{bundle}/{HELPER} --type=renderer --lang=en-US"),
            ps_line(12, f"{bundle}/{LANGUAGE_SERVER} --enable_lsp"),
            ps_line(20, f"{self.other_bundle}/{MAIN}"),
            ps_line(21, "/usr/bin/ps -x -U 501 -o pid=,command="),
            "garbage that is no process",
        )

    def test_the_apps_processes_are_those_running_from_inside_its_bundle(self) -> None:
        bundle = self.app_bundle
        without_main = self.listing(
            ps_line(11, f"{bundle}/{HELPER} --type=renderer --lang=en-US"),
            ps_line(12, f"{bundle}/{LANGUAGE_SERVER} --enable_lsp"),
            ps_line(20, f"{self.other_bundle}/{MAIN}"),
            ps_line(21, "/usr/bin/ps -x -U 501 -o pid=,command="),
            "garbage that is no process",
        )
        app = self.app(self.full_set(), without_main, "")
        self.assertTrue(app.quit(5.0))
        asked = [pid for pid, _ in self.signals]
        self.assertEqual(asked[0], 10)
        self.assertEqual(sorted(asked[1:]), [11, 12])

    def test_only_the_current_users_processes_are_listed(self) -> None:
        self.app("").running()
        (command,) = self.system.commands
        self.assertEqual(command[:3], ["ps", "-x", "-U"])
        self.assertTrue(command[3].isdigit())

    def test_the_app_is_found_wherever_it_is_installed_and_whatever_it_is_called(self) -> None:
        renamed = make_bundle(self.tmp / "My Apps", "Antigravity (copy)", BUNDLE_ID)
        self.assertTrue(self.app(ps_line(7, f"{renamed}/{MAIN}")).running())

    def test_another_app_is_not_the_app(self) -> None:
        self.assertFalse(self.app(ps_line(20, f"{self.other_bundle}/{MAIN}")).running())

    def test_a_bundle_whose_identity_cannot_be_read_is_not_the_app(self) -> None:
        bare = self.tmp / "Bare.app"
        (bare / "Contents").mkdir(parents=True)
        broken = make_bundle(self.tmp, "Broken", BUNDLE_ID)
        (broken / "Contents" / "Info.plist").write_text("not a plist", encoding="utf-8")
        listing = self.listing(ps_line(30, f"{bare}/{MAIN}"), ps_line(31, f"{broken}/{MAIN}"))
        self.assertFalse(self.app(listing).running())

    def test_the_main_process_is_asked_once_and_alone_while_it_is_still_there(self) -> None:
        # Asked together with its helpers the real app crashed or hung; alone it takes them along.
        full = self.full_set()
        app = self.app(full, full, full, "")
        self.assertTrue(app.quit(5.0))
        self.assertEqual(self.signals, [(10, signal.SIGTERM)])

    def test_an_app_that_stays_is_reported_and_still_not_forced(self) -> None:
        app = self.app(self.full_set())
        self.assertFalse(app.quit(0.25))
        self.assertEqual(self.signals, [(10, signal.SIGTERM)])

    def test_what_the_main_process_leaves_behind_is_asked_once_it_has_gone(self) -> None:
        bundle = self.app_bundle
        with_main = self.listing(
            ps_line(10, f"{bundle}/{MAIN}"),
            ps_line(11, f"{bundle}/{HELPER}"),
            ps_line(12, f"{bundle}/{LANGUAGE_SERVER}"),
        )
        # The helper left by itself, the server stayed, and a helper was started while leaving.
        left_behind = self.listing(
            ps_line(12, f"{bundle}/{LANGUAGE_SERVER}"), ps_line(13, f"{bundle}/{HELPER}")
        )
        self.assertTrue(self.app(with_main, left_behind, left_behind, "").quit(5.0))
        asked = self.signals
        self.assertEqual(asked[0], (10, signal.SIGTERM))
        self.assertEqual(sorted(asked[1:]), [(12, signal.SIGTERM), (13, signal.SIGTERM)])

    def test_a_process_that_has_already_gone_is_no_error(self) -> None:
        def gone(_pid: int, _signum: int) -> None:
            raise ProcessLookupError

        app = MacAntigravityApp(run_cmd=FakeSystem(self.full_set(), ""), send_signal=gone)
        self.assertTrue(app.quit(5.0))

    def test_a_listing_that_fails_is_never_read_as_the_app_being_gone(self) -> None:
        app = self.app(self.full_set())
        self.system.ps_code = 1
        with self.assertRaises(OSError):
            app.running()
        with self.assertRaises(OSError):
            app.quit(5.0)
        self.assertEqual(self.signals, [])

    def test_a_listing_that_times_out_is_never_read_as_the_app_being_gone(self) -> None:
        with self.assertRaises(OSError):
            self.app("", timeout_error=True).running()

    def test_the_ids_of_every_process_of_the_app_are_listed(self) -> None:
        self.assertEqual(self.app(self.full_set()).process_ids(), frozenset({10, 11, 12}))
        self.assertEqual(self.app("").process_ids(), frozenset())

    def test_an_app_in_the_usual_place_is_installed_without_asking_the_system(self) -> None:
        make_bundle(self.tmp / "Applications", "Antigravity", BUNDLE_ID)
        self.assertTrue(self.app("").installed())
        self.assertEqual(self.system.commands, [])

    def test_a_bundle_of_that_name_that_is_another_app_is_not_taken_for_it(self) -> None:
        make_bundle(self.tmp / "Applications", "Antigravity", "com.example.other")
        self.assertFalse(self.app("").installed())
        self.assertEqual(self.system.commands[0][:4], ["osascript", "-l", "JavaScript", "-e"])

    def test_an_app_installed_elsewhere_is_found_through_the_system(self) -> None:
        app = self.app("")
        self.system.lookup_output = "/Users/someone/Tools/Antigravity.app\n"
        self.assertTrue(app.installed())
        # The identifier is an argument of the script, never part of its text.
        (command,) = self.system.commands
        self.assertEqual(command[-1], BUNDLE_ID)
        self.assertNotIn(BUNDLE_ID, command[4])

    def test_an_app_the_system_does_not_know_is_not_installed(self) -> None:
        self.assertFalse(self.app("").installed())

    def test_a_lookup_that_fails_is_an_error_and_not_taken_for_an_absence(self) -> None:
        app = self.app("")
        self.system.lookup_code = 1
        with self.assertRaisesRegex(OSError, "no scripting"):
            app.installed()
        with self.assertRaises(OSError):
            self.app("", timeout_error=True).installed()

    def test_opening_the_app_goes_through_its_identifier(self) -> None:
        self.app("").open()
        self.assertEqual(self.system.commands, [["open", "-b", BUNDLE_ID]])

    def test_an_open_the_system_refuses_is_an_error(self) -> None:
        app = self.app("")
        self.system.open_code = 1
        with self.assertRaisesRegex(OSError, "no such app"):
            app.open()

    def test_an_open_that_times_out_is_an_error(self) -> None:
        with self.assertRaises(OSError):
            self.app("", timeout_error=True).open()


def wait_until(condition: Callable[[], bool], seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(sys.platform == "darwin", "macOS process listing")
class RealProcessTest(TempDirTestCase):
    """Real processes whose command lines sit inside a stand-in bundle, as an app's do."""

    FAKE_ID = "com.example.agy-tools-test-app"

    def setUp(self) -> None:
        super().setUp()
        self.bundle = make_bundle(self.tmp, "Fake App", self.FAKE_ID)
        self.app = MacAntigravityApp(self.FAKE_ID)

    def launch(self, command_path: Path, program: str, *args: str) -> subprocess.Popen[str]:
        """Runs `program` under a command line that names `command_path` instead."""
        proc = subprocess.Popen(
            [str(command_path), *args], executable=program, stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(self.discard, proc)
        return proc

    @staticmethod
    def discard(proc: subprocess.Popen[str]) -> None:
        kill_quietly(proc.pid)
        proc.wait()
        if proc.stdout:
            proc.stdout.close()

    def test_every_process_of_the_bundle_is_ended_and_nothing_else(self) -> None:
        main = self.launch(self.bundle / MAIN, "/bin/sleep", "300")
        helper = self.launch(self.bundle / HELPER, "/bin/sleep", "300")
        other = make_bundle(self.tmp, "Other", "com.example.other")
        bystander = self.launch(other / MAIN, "/bin/sleep", "300")
        self.assertTrue(wait_until(self.app.running))
        self.assertTrue(self.app.quit(10.0))
        self.assertEqual(survivors([main.pid, helper.pid]), [])
        self.assertTrue(process_exists(bystander.pid))
        self.assertFalse(self.app.running())

    def test_the_system_lookup_runs_and_knows_no_app_of_an_unknown_identifier(self) -> None:
        # The one real call the installed check makes: it must at least run and answer.
        self.assertFalse(MacAntigravityApp(self.FAKE_ID, app_folders=[]).installed())

    def test_a_process_that_ignores_the_request_is_left_running(self) -> None:
        stubborn = self.launch(self.bundle / MAIN, "/bin/sh", "-c", IGNORES_TERMINATION)
        assert stubborn.stdout is not None
        self.assertEqual(stubborn.stdout.readline().strip(), "ready")
        self.assertFalse(self.app.quit(0.5))
        self.assertTrue(process_exists(stubborn.pid))


if __name__ == "__main__":
    unittest.main()
