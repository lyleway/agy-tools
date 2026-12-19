"""Which of a PreInvocation hook's calls the guard script answers itself, and which it hands on.

The script sits next to a stand-in for `agy-auto` that records how it was started.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

from agylib import hooks
from tests.tmpdir import TempDirTestCase

GUARD_SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "agy-auto-guard"
# Records each start in `calls` (its first argument) and the payload it was given in `stdin`.
FAKE_AGY_AUTO = """#!/bin/sh
echo "$1" >> "$(dirname "$0")/calls"
cat > "$(dirname "$0")/stdin"
case $1 in
  --inline)
    [ -f "$(dirname "$0")/refuse-inline" ] && exit 1
    printf '%s' '{"answered":"inline"}'
    ;;
  --guard)
    printf '%s' '{"answered":"guard"}'
    ;;
esac
"""


def payload(user_input: str, *, spaced: bool = False) -> str:
    """The hook payload as agy writes it: compact, keys in alphabetical order."""
    fields = {
        "conversationId": "conv-1",
        "hookEventName": "PreInvocation",
        "invocationNum": 0,
        "lastUserInput": user_input,
        "modelName": "gemini-3.8-flash-high",
    }
    return json.dumps(fields, separators=(", ", ": ") if spaced else (",", ":"))


@unittest.skipIf(sys.platform == "win32", "POSIX shell guard script")
class GuardRoutingTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        shutil.copy(GUARD_SCRIPT, self.bin / "agy-auto-guard")
        self.install_agy_auto(self.bin)

    @staticmethod
    def install_agy_auto(directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        fake = directory / "agy-auto"
        fake.write_text(FAKE_AGY_AUTO, encoding="utf-8")
        fake.chmod(0o755)
        return fake

    def _run(self, raw: str, **env: str) -> subprocess.CompletedProcess[str]:
        inherited = {
            key: value
            for key, value in os.environ.items()
            if key not in (hooks.EVENTS_ENV, hooks.PASSTHROUGH_ENV, hooks.AUTO_BIN_ENV)
        }
        return subprocess.run(
            [str(self.bin / "agy-auto-guard")],
            input=raw,
            env={**inherited, **env},
            capture_output=True,
            text=True,
            check=False,
        )

    def calls(self) -> list[str]:
        record = self.bin / "calls"
        return record.read_text(encoding="utf-8").split() if record.exists() else []

    def handed_over(self) -> str:
        return (self.bin / "stdin").read_text(encoding="utf-8")

    def test_a_command_is_answered_by_the_inline_handler(self) -> None:
        raw = payload("/swap 2")
        for env in ({hooks.EVENTS_ENV: "x"}, {hooks.PASSTHROUGH_ENV: "1"}, {}):
            with self.subTest(env=env):
                (self.bin / "calls").unlink(missing_ok=True)
                result = self._run(raw, **env)
                self.assertEqual(json.loads(result.stdout), {"answered": "inline"})
                self.assertEqual((result.returncode, self.calls()), (0, ["--inline"]))
                self.assertEqual(self.handed_over(), raw)

    def test_a_space_after_the_colon_does_not_hide_a_command(self) -> None:
        result = self._run(payload("/doctor", spaced=True), **{hooks.EVENTS_ENV: "x"})
        self.assertEqual(json.loads(result.stdout), {"answered": "inline"})

    def test_a_message_that_is_no_command_never_starts_the_handler(self) -> None:
        for text in ("hello", " /swap", "run /swap now", "", "路径 /usr/bin"):
            with self.subTest(text=text):
                (self.bin / "calls").unlink(missing_ok=True)
                result = self._run(payload(text), **{hooks.EVENTS_ENV: "x"})
                self.assertEqual((result.returncode, result.stdout.strip()), (0, "{}"))
                self.assertEqual(self.calls(), [])

    def test_the_key_inside_a_message_is_not_taken_for_the_key(self) -> None:
        # The user's own text may contain what the filter looks for, quotes escaped as JSON does.
        raw = payload('hello "lastUserInput":"/swap"')
        result = self._run(raw, **{hooks.EVENTS_ENV: "x"})
        self.assertEqual((result.stdout.strip(), self.calls()), ("{}", []))

    def test_a_slash_message_the_handler_refuses_goes_on_as_any_other(self) -> None:
        (self.bin / "refuse-inline").touch()
        raw = payload("/my-own-skill")
        supervised = self._run(raw, **{hooks.EVENTS_ENV: "x"})
        self.assertEqual((supervised.returncode, supervised.stdout.strip()), (0, "{}"))
        self.assertEqual(self.calls(), ["--inline"])
        (self.bin / "calls").unlink()
        plain = self._run(raw)
        self.assertEqual(json.loads(plain.stdout), {"answered": "guard"})
        self.assertEqual(self.calls(), ["--inline", "--guard"])
        self.assertEqual(self.handed_over(), raw)

    def test_a_plain_session_hands_the_whole_payload_to_the_guard(self) -> None:
        raw = payload("hello")
        result = self._run(raw)
        self.assertEqual(json.loads(result.stdout), {"answered": "guard"})
        self.assertEqual((self.calls(), self.handed_over()), (["--guard"], raw))

    def test_supervised_and_deliberately_unsupervised_sessions_get_the_empty_answer(self) -> None:
        for name in (hooks.EVENTS_ENV, hooks.PASSTHROUGH_ENV):
            with self.subTest(env=name):
                result = self._run(payload("hello"), **{name: "x"})
                self.assertEqual((result.returncode, result.stdout.strip()), (0, "{}"))
                self.assertEqual(self.calls(), [])

    def test_a_payload_without_the_message_is_no_command(self) -> None:
        result = self._run('{"hookEventName":"PreInvocation"}', **{hooks.EVENTS_ENV: "x"})
        self.assertEqual((result.stdout.strip(), self.calls()), ("{}", []))

    def test_the_agy_auto_that_started_the_session_is_the_one_run(self) -> None:
        # The hook script is a copy in ~/.local/bin: nothing says an agy-auto sits beside it.
        (self.bin / "agy-auto").unlink()
        elsewhere = self.install_agy_auto(self.tmp / "app" / "core" / "bin")
        raw = payload("/swap 2")
        result = self._run(raw, **{hooks.EVENTS_ENV: "x", hooks.AUTO_BIN_ENV: str(elsewhere)})
        self.assertEqual(json.loads(result.stdout), {"answered": "inline"})
        # The stand-in keeps its records beside itself.
        self.assertEqual((elsewhere.parent / "stdin").read_text(encoding="utf-8"), raw)

    def test_without_an_agy_auto_to_ask_the_hook_still_answers_and_never_fails(self) -> None:
        (self.bin / "agy-auto").unlink()
        gone = {hooks.AUTO_BIN_ENV: str(self.tmp / "gone" / "agy-auto")}
        for text in ("/swap 2", "hello"):
            for env in ({}, {hooks.EVENTS_ENV: "x"}, {hooks.PASSTHROUGH_ENV: "1"}, gone):
                with self.subTest(text=text, env=env):
                    result = self._run(payload(text), **env)
                    self.assertEqual(
                        (result.returncode, result.stdout.strip(), result.stderr), (0, "{}", "")
                    )

    def test_an_agy_auto_that_cannot_be_run_is_no_failure_either(self) -> None:
        (self.bin / "agy-auto").chmod(0o644)
        result = self._run(payload("/swap 2"), **{hooks.EVENTS_ENV: "x"})
        self.assertEqual((result.returncode, result.stdout.strip(), result.stderr), (0, "{}", ""))

    def test_a_large_payload_arrives_whole(self) -> None:
        raw = payload("/swap " + "x" * 300_000)
        result = self._run(raw)
        self.assertEqual(json.loads(result.stdout), {"answered": "inline"})
        self.assertEqual(self.handed_over(), raw)

    def test_a_huge_message_of_any_kind_does_not_make_the_hook_slow(self) -> None:
        # Cutting the message out of the payload by pattern takes quadratic time in bash
        # when the pattern does not match: seconds for a pasted log, a minute for a book.
        huge = {
            "command": payload("/swap " + "x" * 300_000),
            "message": payload("hello " + "x" * 300_000),
            "chinese": payload("你好" + "汉" * 100_000),
            "no message": payload("").replace("lastUserInput", "other"),
        }
        for name, raw in huge.items():
            with self.subTest(payload=name):
                started = time.monotonic()
                result = self._run(raw, LC_ALL="en_US.UTF-8", **{hooks.EVENTS_ENV: "x"})
                self.assertEqual(result.returncode, 0)
                self.assertLess(time.monotonic() - started, 5.0)

    def test_a_payload_split_over_lines_is_kept_whole(self) -> None:
        raw = payload("/swap 2").replace(",", ",\n")
        self._run(raw)
        self.assertEqual(self.handed_over(), raw.replace("\n", ""))


if __name__ == "__main__":
    unittest.main()
