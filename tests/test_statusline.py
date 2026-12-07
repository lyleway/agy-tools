"""The status line helper and the `--settings` entry that puts it in front of the user's own."""

from __future__ import annotations

import json
import shlex
import signal
import stat
import subprocess
import sys
import unittest
from pathlib import Path

from agylib.statusline import HELPER_SCRIPT, install_helper, status_line_settings
from tests.tmpdir import TempDirTestCase

PAYLOAD = '{"email":"a@x.com","quota":{"gemini-5h":{"remaining_fraction":0.5}}}'


def _line(settings: dict[str, object]) -> dict[str, object]:
    line = settings["statusLine"]
    assert isinstance(line, dict)
    return line


def _ignore_sigpipe() -> None:
    if sys.platform != "win32":  # Windows has no SIGPIPE
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)


class InstallHelperTest(TempDirTestCase):
    def test_writes_the_script_and_leaves_a_current_one_alone(self) -> None:
        path = self.tmp / "bin" / "helper"
        install_helper(path)
        self.assertEqual(path.read_text(encoding="utf-8"), HELPER_SCRIPT)
        stamp = path.stat().st_mtime_ns
        install_helper(path)
        self.assertEqual(path.stat().st_mtime_ns, stamp)

    @unittest.skipIf(sys.platform == "win32", "Windows has no execute permission bit")
    def test_the_script_is_executable(self) -> None:
        path = self.tmp / "bin" / "helper"
        install_helper(path)
        self.assertTrue(path.stat().st_mode & stat.S_IXUSR)

    def test_replaces_a_stale_script(self) -> None:
        path = self.tmp / "helper"
        path.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        install_helper(path)
        self.assertEqual(path.read_text(encoding="utf-8"), HELPER_SCRIPT)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["helper"])


class SessionSettingsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.helper = self.tmp / "my bin" / "helper"
        self.live = self.tmp / "live" / "1.json"
        self.user = self.tmp / "settings.json"

    def _settings(self, user: object | None = None) -> dict[str, object]:
        if user is not None:
            self.user.write_text(json.dumps({"statusLine": user}), encoding="utf-8")
        return _line(status_line_settings(self.helper, self.live, self.user))

    def test_without_a_status_line_of_the_user_the_helper_shows_nothing_below_the_built_in(
        self,
    ) -> None:
        line = self._settings()
        self.assertEqual(line["type"], "command")
        self.assertIs(line["stack_with_default"], True)
        self.assertEqual(shlex.split(str(line["command"])), [str(self.helper), str(self.live)])

    def test_a_missing_settings_path_means_no_status_line_of_the_user(self) -> None:
        self.assertEqual(
            _line(status_line_settings(self.helper, self.live, None)), self._settings()
        )

    def test_the_users_command_and_options_are_kept(self) -> None:
        line = self._settings(
            {"type": "command", "command": "~/bar.sh 'x'", "padding": 1, "stack_with_default": True}
        )
        self.assertEqual(line["padding"], 1)
        self.assertIs(line["stack_with_default"], True)
        self.assertEqual(
            shlex.split(str(line["command"])), [str(self.helper), str(self.live), "~/bar.sh 'x'"]
        )

    def test_options_the_user_did_not_set_stay_unset(self) -> None:
        line = self._settings({"command": "echo hi"})
        self.assertEqual(sorted(line), ["command", "type"])

    def test_a_disabled_or_unusable_status_line_of_the_user_is_ignored(self) -> None:
        silent = self._settings()
        for user in (
            {"command": "echo hi", "enabled": False},
            {"command": "echo hi", "type": "other"},
            {"command": "   "},
            {"command": 3},
            {"padding": 1},
            "echo hi",
        ):
            self.assertEqual(self._settings(user), silent, user)

    def test_an_unreadable_settings_file_is_ignored(self) -> None:
        self.user.write_text("{not json", encoding="utf-8")
        self.assertEqual(
            _line(status_line_settings(self.helper, self.live, self.user)), self._settings()
        )
        self.user.unlink()
        self.assertEqual(
            _line(status_line_settings(self.helper, self.live, self.user)), self._settings()
        )


@unittest.skipIf(sys.platform == "win32", "the helper is a POSIX shell script")
class HelperScriptTest(TempDirTestCase):
    """The helper as agy runs it: `sh -c <command>` with the payload on stdin."""

    def setUp(self) -> None:
        super().setUp()
        self.helper = self.tmp / "my bin" / "helper"
        self.live = self.tmp / "live" / "1.json"
        self.live.parent.mkdir()
        install_helper(self.helper)

    def _run(
        self,
        user: object | None = None,
        payload: str = PAYLOAD,
        live: Path | None = None,
        ignore_sigpipe: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        settings = self.tmp / "settings.json"
        settings.write_text(json.dumps({"statusLine": user} if user else {}), encoding="utf-8")
        line = _line(status_line_settings(self.helper, live or self.live, settings))
        command = str(line["command"])
        return subprocess.run(
            ["sh", "-c", command],
            input=payload,
            capture_output=True,
            text=True,
            check=False,
            preexec_fn=_ignore_sigpipe if ignore_sigpipe else None,
        )

    def test_keeps_the_payload_and_prints_nothing_without_a_user_command(self) -> None:
        done = self._run()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertEqual(self.live.read_text(encoding="utf-8"), PAYLOAD)
        self.assertEqual(sorted(p.name for p in self.live.parent.iterdir()), ["1.json"])

    def test_only_the_owner_can_read_the_payload(self) -> None:
        self._run()
        self.assertEqual(stat.S_IMODE(self.live.stat().st_mode), 0o600)

    def test_the_newest_payload_replaces_the_older(self) -> None:
        self._run(payload='{"n":1}')
        self._run(payload='{"n":2}')
        self.assertEqual(self.live.read_text(encoding="utf-8"), '{"n":2}')

    def test_the_users_command_gets_the_same_input_and_its_output_is_shown(self) -> None:
        done = self._run({"command": "cat; echo ' | mine'"})
        self.assertEqual(done.stdout, f"{PAYLOAD} | mine\n")
        self.assertEqual(self.live.read_text(encoding="utf-8"), PAYLOAD)

    def test_the_exit_status_is_the_users_commands(self) -> None:
        self.assertEqual(self._run({"command": "cat >/dev/null; exit 7"}).returncode, 7)

    def test_a_user_command_that_never_reads_leaves_no_noise(self) -> None:
        # A parent that ignores SIGPIPE hands that on, so the helper's write fails with EPIPE.
        done = self._run({"command": "echo hi"}, payload="x" * 1_000_000, ignore_sigpipe=True)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "hi\n", ""))

    def test_a_payload_that_cannot_be_kept_does_not_stop_the_users_command(self) -> None:
        done = self._run({"command": "cat; echo"}, live=self.tmp / "missing" / "1.json")
        self.assertEqual(done.stdout, f"{PAYLOAD}\n")
        self.assertFalse((self.tmp / "missing").exists())


if __name__ == "__main__":
    unittest.main()
