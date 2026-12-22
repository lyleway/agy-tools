"""The status line helper, the HUD it can show, and the `--settings` entry that wires them up."""

from __future__ import annotations

import json
import os
import shlex
import signal
import stat
import subprocess
import sys
import unittest
from pathlib import Path

from agylib import hud
from agylib.statusline import (
    HELPER_SCRIPT,
    install_helper,
    install_hud,
    status_line_settings,
)
from tests.support import FIXTURES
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


class InstallHudTest(TempDirTestCase):
    def test_copies_the_program_and_leaves_a_current_copy_alone(self) -> None:
        path = self.tmp / "bin" / "agy-hud.py"
        install_hud(path)
        self.assertEqual(
            path.read_text(encoding="utf-8"), Path(hud.__file__).read_text(encoding="utf-8")
        )
        stamp = path.stat().st_mtime_ns
        install_hud(path)
        self.assertEqual(path.stat().st_mtime_ns, stamp)

    def test_replaces_an_older_copy_and_leaves_nothing_behind(self) -> None:
        path = self.tmp / "agy-hud.py"
        path.write_text("print('old')\n", encoding="utf-8")
        install_hud(path)
        self.assertEqual(
            path.read_text(encoding="utf-8"), Path(hud.__file__).read_text(encoding="utf-8")
        )
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["agy-hud.py"])

    @unittest.skipIf(sys.platform == "win32", "Windows has no execute permission bit")
    def test_the_copy_is_for_an_interpreter_not_for_execution(self) -> None:
        path = self.tmp / "agy-hud.py"
        install_hud(path)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)


class SessionSettingsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.helper = self.tmp / "my bin" / "helper"
        self.hud = self.tmp / "my bin" / "agy-hud.py"
        self.live = self.tmp / "live" / "1.json"
        self.user = self.tmp / "settings.json"

    def _write(self, settings: dict[str, object]) -> None:
        self.user.write_text(json.dumps(settings), encoding="utf-8")

    def _settings(self, user: object | None = None) -> dict[str, object]:
        if user is not None:
            self._write({"statusLine": user})
        return _line(status_line_settings(self.helper, self.live, self.user))

    def _command_words(self, hud_script: Path | None, *, quota_shown: bool = False) -> list[str]:
        line = _line(
            status_line_settings(
                self.helper, self.live, self.user, hud_script, quota_shown=quota_shown
            )
        )
        return shlex.split(str(line["command"]))

    def _hud_words(self, *, quota_shown: bool = False) -> list[str] | None:
        """The command the helper is told to run for the HUD; None when it is told none."""
        words = self._command_words(self.hud, quota_shown=quota_shown)
        self.assertEqual(words[:2], [str(self.helper), str(self.live)])
        return shlex.split(words[2]) if len(words) > 2 else None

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

    def test_the_hud_runs_in_a_bare_interpreter_when_the_user_has_no_status_line(self) -> None:
        self.assertEqual(self._hud_words(), ["exec", sys.executable, "-I", "-S", str(self.hud)])
        line = _line(status_line_settings(self.helper, self.live, None, self.hud))
        self.assertEqual(sorted(line), ["command", "stack_with_default", "type"])
        self.assertIs(line["stack_with_default"], True)

    def test_the_hud_is_told_which_indicators_agy_shows_itself(self) -> None:
        self._write({"usageIndicators": ["reset", "bogus", "context", 3]})
        words = self._hud_words()
        assert words is not None
        self.assertEqual(words[-2:], [str(self.hud), "context,reset"])

    def test_indicators_that_are_no_list_are_ignored(self) -> None:
        for shown in ("context", {"context": True}, None, 3):
            self._write({"usageIndicators": shown})
            self.assertEqual(
                self._hud_words(), ["exec", sys.executable, "-I", "-S", str(self.hud)], shown
            )

    def test_the_hud_is_told_to_leave_out_a_quota_the_caller_shows(self) -> None:
        words = self._hud_words(quota_shown=True)
        assert words is not None
        self.assertEqual(words[-2:], [str(self.hud), "quota,reset"])

    def test_a_quota_the_caller_shows_joins_the_indicators_agy_shows_once(self) -> None:
        for listed, told in (
            (["context"], "context,quota,reset"),
            (["reset", "context"], "context,quota,reset"),
            (["quota", "reset"], "quota,reset"),
        ):
            self._write({"usageIndicators": listed})
            words = self._hud_words(quota_shown=True)
            assert words is not None
            self.assertEqual(words[-1], told, listed)

    def test_a_status_line_of_the_user_is_the_same_whoever_shows_the_quota(self) -> None:
        self._write({"statusLine": {"command": "echo mine"}})
        self.assertEqual(
            self._command_words(self.hud, quota_shown=True),
            [str(self.helper), str(self.live), "echo mine"],
        )

    def test_a_status_line_of_the_user_is_never_replaced_by_the_hud(self) -> None:
        self._write({"statusLine": {"command": "echo mine"}})
        self.assertEqual(
            self._command_words(self.hud), [str(self.helper), str(self.live), "echo mine"]
        )

    def test_a_status_line_the_user_switched_off_stays_off(self) -> None:
        self._write({"statusLine": {"command": "echo mine", "enabled": False}})
        self.assertIsNone(self._hud_words())

    def test_a_status_line_the_user_cannot_use_does_not_keep_the_hud_away(self) -> None:
        for user in ({"command": "echo hi", "type": "other"}, {"command": "  "}, {"padding": 1}):
            self._write({"statusLine": user})
            self.assertIsNotNone(self._hud_words(), user)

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
        self.hud = self.tmp / "my bin" / "agy-hud.py"
        self.live = self.tmp / "live" / "1.json"
        self.live.parent.mkdir()
        install_helper(self.helper)
        install_hud(self.hud)

    def _run(
        self,
        user: object | None = None,
        payload: str = PAYLOAD,
        live: Path | None = None,
        ignore_sigpipe: bool = False,
        hud_script: Path | None = None,
        quota_shown: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        settings = self.tmp / "settings.json"
        settings.write_text(json.dumps({"statusLine": user} if user else {}), encoding="utf-8")
        line = _line(
            status_line_settings(
                self.helper, live or self.live, settings, hud_script, quota_shown=quota_shown
            )
        )
        command = str(line["command"])
        return subprocess.run(
            ["sh", "-c", command],
            input=payload,
            capture_output=True,
            text=True,
            check=False,
            preexec_fn=_ignore_sigpipe if ignore_sigpipe else None,
            env={**os.environ, "NO_COLOR": "1"},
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

    def test_the_hud_shows_what_the_payload_says_and_the_payload_is_still_kept(self) -> None:
        payload = (FIXTURES / "status" / "confirm.json").read_text(encoding="utf-8")
        done = self._run(payload=payload, hud_script=self.hud)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("⚑ 待确认 · 5小时"), lines[0])
        self.assertTrue(lines[1].startswith("上下文 "), lines[1])
        self.assertEqual(json.loads(self.live.read_text(encoding="utf-8")), json.loads(payload))

    def test_the_hud_leaves_out_a_quota_the_caller_shows(self) -> None:
        payload = (FIXTURES / "status" / "confirm.json").read_text(encoding="utf-8")
        done = self._run(payload=payload, hud_script=self.hud, quota_shown=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], "⚑ 待确认 · a@x.com (Google AI Pro) · work · Fix Login Bug")
        self.assertTrue(lines[1].startswith("上下文 "), lines[1])
        self.assertEqual(json.loads(self.live.read_text(encoding="utf-8")), json.loads(payload))

    def test_a_hud_that_fails_costs_the_status_line_nothing_else(self) -> None:
        done = self._run(hud_script=self.hud)  # not a full payload: the HUD has little to say
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.live.read_text(encoding="utf-8"), PAYLOAD)
        self.hud.write_text("raise SystemExit(5)\n", encoding="utf-8")
        done = self._run(hud_script=self.hud)
        self.assertEqual((done.returncode, done.stdout), (5, ""))
        self.assertEqual(self.live.read_text(encoding="utf-8"), PAYLOAD)

    def test_a_payload_that_cannot_be_kept_does_not_stop_the_users_command(self) -> None:
        done = self._run({"command": "cat; echo"}, live=self.tmp / "missing" / "1.json")
        self.assertEqual(done.stdout, f"{PAYLOAD}\n")
        self.assertFalse((self.tmp / "missing").exists())


if __name__ == "__main__":
    unittest.main()
