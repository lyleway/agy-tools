"""query_usage and query_models against a scripted stand-in for agy (tests/fake_usage_agy.py)."""

from __future__ import annotations

import errno
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from agylib import probe
from agylib._platform import darwin
from agylib.catalog import parse_models
from agylib.errors import ProbeCancelledError
from agylib.probe import AgyResult
from agylib.quota import parse_usage
from tests.support import FAKE_USAGE_AGY, kill_quietly, survivors


class QueryUsageTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # A space in the path: the real stub directory sits under the user's home.
        self.root = Path(tmp.name) / "with space"
        self.gemini = self.root / "gemini"
        self.record_file = self.root / "record.json"
        self.root.mkdir()
        for patch in (
            mock.patch.object(probe, "AGY_BIN", FAKE_USAGE_AGY),
            mock.patch.object(probe, "PROBE_BIN_DIR", self.root / "bin"),
            mock.patch.dict(os.environ, {"FAKE_USAGE_RECORD": str(self.record_file)}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def _record(self) -> dict[str, object]:
        record: dict[str, object] = json.loads(self.record_file.read_text(encoding="utf-8"))
        return record

    def _pids(self) -> list[int]:
        record = self._record()
        pids = [record["pid"], record["helper_pid"]]
        return [pid for pid in pids if isinstance(pid, int)]

    @staticmethod
    def _rows(result: AgyResult) -> int:
        usage = parse_usage(result.stdout)
        return len(usage.rows) if usage else 0

    def _run(
        self,
        mode: str,
        helper: bool = False,
        models: bool = False,
        cancel: threading.Event | None = None,
    ) -> AgyResult:
        env = {"FAKE_USAGE_MODE": mode, "FAKE_USAGE_HELPER": "1" if helper else ""}
        try:
            with mock.patch.dict(os.environ, env):
                if models:
                    return probe.query_models(self.gemini, cancel)
                return probe.query_usage(self.gemini, cancel)
        finally:
            if self.record_file.exists():
                for pid in self._pids():
                    self.addCleanup(kill_quietly, pid)

    def test_successful_probe_returns_the_report(self) -> None:
        result = self._run("report")
        self.assertEqual((result.code, result.outcome), (0, "exited"))
        self.assertEqual(self._rows(result), 4)

    def test_agy_is_started_with_the_usage_command_and_a_dumb_terminal(self) -> None:
        self._run("report")
        record = self._record()
        self.assertEqual(record["argv"], ["--gemini_dir", str(self.gemini), "usage", "--json"])
        self.assertEqual(record["term"], "dumb")

    def test_the_caller_may_add_variables_and_choose_the_folder_but_not_unset_the_precautions(
        self,
    ) -> None:
        folder = self.root / "work"
        folder.mkdir()
        with mock.patch.dict(os.environ, {"FAKE_USAGE_MODE": "report"}):
            result = probe.run_agy(
                self.gemini,
                ["usage", "--json"],
                probe.PROBE_TIMEOUT_SECONDS,
                extra_env={"FAKE_USAGE_EXTRA": "from the caller", "TERM": "xterm"},
                cwd=folder,
            )
        self.assertEqual((result.code, result.outcome), (0, "exited"))
        record = self._record()
        self.assertEqual(record["extra"], "from the caller")
        self.assertEqual(Path(str(record["cwd"])).resolve(), folder.resolve())
        # What keeps agy off the user's terminal is the probe's to decide, not the caller's.
        self.assertEqual(record["term"], "dumb")

    def test_open_stub_comes_first_on_path_and_the_rest_of_path_survives(self) -> None:
        self._run("report")
        record = self._record()
        stub_dir = str(self.root / "bin")
        stub_name = "rundll32.exe" if sys.platform == "win32" else "open"
        self.assertEqual(Path(str(record["open"])), Path(stub_dir) / stub_name)
        self.assertEqual(record["path"], stub_dir + os.pathsep + os.environ["PATH"])

    def test_browser_login_fallback_fails_the_probe_at_once_and_kills_agy(self) -> None:
        started = time.monotonic()
        result = self._run("oauth")
        elapsed = time.monotonic() - started
        self.assertEqual(result.outcome, "oauth_prompt")
        self.assertNotEqual(result.stderr, "")
        # The point is not waiting out the timeout; a probe normally ends within a second.
        self.assertLess(elapsed, 10)
        self.assertEqual(survivors(self._pids()), [])

    def test_other_open_calls_do_not_fail_the_probe(self) -> None:
        result = self._run("other_open")
        self.assertEqual((result.code, result.outcome), (0, "exited"))
        self.assertEqual(self._rows(result), 4)

    def test_a_whole_report_ends_the_probe_without_waiting_for_agy_to_shut_down(self) -> None:
        started = time.monotonic()
        result = self._run("linger", helper=True)
        elapsed = time.monotonic() - started
        self.assertEqual((result.code, result.outcome), (0, "exited"))
        self.assertEqual(self._rows(result), 4)
        self.assertLess(elapsed, 10)
        self.assertEqual(survivors(self._pids()), [])

    @unittest.skipIf(sys.platform == "win32", "process groups are POSIX")
    def test_a_kill_the_system_refuses_does_not_turn_a_whole_report_into_a_failure(self) -> None:
        if sys.platform == "win32":
            return
        # agy can exit between the probe's last look and its kill; macOS then refuses the
        # signal (EPERM) although the group is gone.
        kill = os.killpg

        def kill_then_refuse(pgid: int, signum: int) -> None:
            kill(pgid, signum)
            raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))

        with mock.patch.object(os, "killpg", kill_then_refuse):
            result = self._run("linger")
        self.assertEqual((result.code, result.outcome), (0, "exited"))
        self.assertEqual(self._rows(result), 4)

    def test_a_report_arriving_in_pieces_is_awaited_until_whole(self) -> None:
        result = self._run("chunked")
        self.assertEqual((result.code, result.outcome), (0, "exited"))
        self.assertEqual(self._rows(result), 4)

    def test_hanging_agy_times_out_and_its_whole_process_group_is_killed(self) -> None:
        started = time.monotonic()
        with mock.patch.object(probe, "PROBE_TIMEOUT_SECONDS", 1):
            result = self._run("hang", helper=True)
        elapsed = time.monotonic() - started
        self.assertEqual(result.outcome, "timeout")
        self.assertGreaterEqual(elapsed, 1)
        self.assertLess(elapsed, 10)
        self.assertEqual(len(self._pids()), 2)
        self.assertEqual(survivors(self._pids()), [])

    def test_failing_agy_reports_its_exit_status_and_stderr(self) -> None:
        result = self._run("error")
        self.assertEqual(result, AgyResult(3, "", "boom\n", "exited"))

    def test_missing_agy_binary_is_reported_not_raised(self) -> None:
        with mock.patch.object(probe, "AGY_BIN", self.root / "missing"):
            result = self._run("report")
        self.assertEqual((result.code, result.stdout, result.outcome), (-1, "", "exited"))
        self.assertNotEqual(result.stderr, "")

    def test_stub_is_executable_and_repaired_when_damaged(self) -> None:
        stub_name = "rundll32.exe" if sys.platform == "win32" else "open"
        stub = self.root / "bin" / stub_name
        self._run("report")
        self.assertTrue(os.access(stub, os.X_OK))
        if sys.platform == "win32":
            expected = stub.read_bytes()
            stub.write_bytes(b"damaged")
            self._run("report")
            self.assertEqual(stub.read_bytes(), expected)
        else:
            for damage in (
                lambda: stub.write_text("#!/bin/sh\nexit 1\n"),
                lambda: stub.chmod(0o644),
            ):
                damage()
                self._run("report")
                self.assertEqual(
                    stub.read_text(encoding="utf-8"),
                    darwin.open_stub_script(probe.OAUTH_MARKER_ENV),
                )
                self.assertTrue(os.access(stub, os.X_OK))
        self.assertEqual([p.name for p in stub.parent.iterdir()], [stub_name])

    def test_the_models_are_asked_for_with_the_same_precautions(self) -> None:
        result = self._run("report", models=True)
        self.assertEqual((result.code, result.outcome), (0, "exited"))
        self.assertEqual(len(parse_models(result.stdout)), 6)
        record = self._record()
        self.assertEqual(record["argv"], ["--gemini_dir", str(self.gemini), "models"])
        self.assertEqual(record["term"], "dumb")
        stub_name = "rundll32.exe" if sys.platform == "win32" else "open"
        self.assertEqual(Path(str(record["open"])), self.root / "bin" / stub_name)

    def test_browser_login_fallback_ends_a_model_query_at_once_too(self) -> None:
        started = time.monotonic()
        result = self._run("oauth", models=True)
        self.assertEqual(result.outcome, "oauth_prompt")
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(survivors(self._pids()), [])

    def test_a_hanging_model_query_times_out_and_its_process_group_is_killed(self) -> None:
        with mock.patch.object(probe, "MODELS_TIMEOUT_SECONDS", 1):
            result = self._run("hang", helper=True, models=True)
        self.assertEqual(result.outcome, "timeout")
        self.assertEqual(survivors(self._pids()), [])

    def test_a_cancelled_probe_kills_agy_and_raises(self) -> None:
        cancel = threading.Event()
        # Only once agy is running, so there is something to give up on.
        waiter = threading.Thread(target=self._cancel_when_running, args=(cancel,), daemon=True)
        waiter.start()
        started = time.monotonic()
        with self.assertRaises(ProbeCancelledError):
            self._run("hang", helper=True, cancel=cancel)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(survivors(self._pids()), [])

    def _cancel_when_running(self, cancel: threading.Event) -> None:
        while not self.record_file.exists():
            time.sleep(0.02)
        cancel.set()


if __name__ == "__main__":
    unittest.main()
