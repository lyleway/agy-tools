"""The terminal title the HUD program words from a status payload."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unicodedata
import unittest

from agylib import hud
from tests.support import STATUS_FIXTURES, recorded_status
from tests.tmpdir import TempDirTestCase

TITLE = "Fix Login Bug"


def _title(payload: object, *, elsewhere: str = "") -> str:
    """What agy would make the title of the tab from `payload`; empty when nothing is printed."""
    argv = ["agy-hud.py", hud.TAB_FLAG] + ([elsewhere] if elsewhere else [])
    return hud.run(argv, json.dumps(payload).encode(), {"NO_COLOR": "1"})


def _cells(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


class MarkTest(unittest.TestCase):
    def test_each_real_payload_has_its_mark(self) -> None:
        marks = {
            "starting": "… work",
            "idle": f"✓ {TITLE}",
            "working": f"● {TITLE}",
            "subagents": f"● {TITLE}",
            "confirm": f"? {TITLE}",
            "question": f"? {TITLE}",
            "review": f"? {TITLE}",
            "subagent_idle": f"● [1] {TITLE}",
        }
        for name, title in marks.items():
            self.assertEqual(_title(recorded_status(name)), f"{title}\n", name)

    def test_the_subagents_that_run_are_counted(self) -> None:
        running = [{"status": "running"}, {"status": "running"}, {"status": "done"}]
        self.assertEqual(_title(recorded_status(subagents=running)), f"● [2] {TITLE}\n")

    def test_an_error_is_marked_before_everything_else(self) -> None:
        self.assertEqual(_title(recorded_status("confirm", agent_state="error")), f"✗ {TITLE}\n")

    def test_a_payload_that_does_not_say_what_the_session_does_leaves_the_title_alone(self) -> None:
        payload = recorded_status()
        del payload["agent_state"]
        self.assertEqual(_title(payload), "")

    def test_a_session_with_nothing_to_name_it_by_leaves_the_title_alone(self) -> None:
        self.assertEqual(_title(recorded_status(conversation_title="", cwd="")), "")

    def test_the_indicators_shown_elsewhere_make_no_difference(self) -> None:
        payload = recorded_status("confirm")
        self.assertEqual(_title(payload, elsewhere="context,quota"), _title(payload))


class BodyTest(TempDirTestCase):
    def test_the_conversation_names_the_tab(self) -> None:
        self.assertEqual(_title(recorded_status(cwd="/a/b")), f"✓ {TITLE}\n")

    def test_without_a_conversation_the_folder_and_its_branch_do(self) -> None:
        repo = self.tmp / "web-app"
        (repo / ".git").mkdir(parents=True)
        (repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        payload = recorded_status(conversation_title="", cwd=str(repo))
        self.assertEqual(_title(payload), "✓ web-app (main)\n")
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertEqual(_title({**payload, "cwd": str(plain)}), "✓ plain\n")

    def test_a_long_body_is_cut_so_that_the_mark_stays(self) -> None:
        for body in ("x" * 60, "测试" * 30, "é" * 40):
            line = _title(recorded_status("confirm", conversation_title=body)).rstrip("\n")
            self.assertTrue(line.startswith("? "), line)
            self.assertTrue(line.endswith("…"), line)
            self.assertLessEqual(_cells(line[2:]), 26, line)

    def test_a_body_that_fits_is_kept_whole(self) -> None:
        body = "测" * 13  # a wide character takes two cells
        self.assertEqual(_title(recorded_status(conversation_title=body)), f"✓ {body}\n")


class UntrustedTextTest(unittest.TestCase):
    def test_control_characters_from_the_payload_never_reach_the_terminal(self) -> None:
        hostile = "a\x1b]0;pwn\x07b\u202ec\u200bd\r\n\x00"
        line = _title(recorded_status(conversation_title=hostile, cwd=f"/x/{hostile}"))
        self.assertEqual(line.count("\n"), 1)
        self.assertEqual([ch for ch in line.rstrip("\n") if not ch.isprintable()], [])
        folder = _title(recorded_status(conversation_title="", cwd=f"/x/{hostile}"))
        self.assertEqual([ch for ch in folder.rstrip("\n") if not ch.isprintable()], [])


class ProgramTest(unittest.TestCase):
    """The program as agy runs its title command: a bare interpreter and the payload on stdin."""

    def _run(self, payload: bytes) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-I", "-S", hud.__file__, hud.TAB_FLAG],
            input=payload,
            capture_output=True,
            check=False,
            env={**os.environ, "NO_COLOR": "1"},
        )

    def test_it_prints_one_line_as_utf8(self) -> None:
        done = self._run((STATUS_FIXTURES / "confirm.json").read_bytes())
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertEqual(done.stdout.decode("utf-8"), f"? {TITLE}\n")

    def test_input_that_is_no_status_prints_nothing_and_fails_quietly(self) -> None:
        for raw in (b"", b"not json", b"\xff\xfe", b"[1]"):
            done = self._run(raw)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""), raw)


if __name__ == "__main__":
    unittest.main()
