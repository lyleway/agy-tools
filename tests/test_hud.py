"""The HUD program: what each real status payload becomes, and what it must never do."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import unicodedata
import unittest
from pathlib import Path

from agylib import hud
from tests.support import FIXTURES
from tests.tmpdir import TempDirTestCase

STATUS = FIXTURES / "status"
_SGR = re.compile(r"\x1b\[[0-9;]*m")
IDLE = [
    "○ 空闲 · 5小时 ███░░░░░ 剩38% ↻3时05分 · 每周 ██████░░ 剩80% ↻5天6时 · 上下文 ░░░░░░░░ 已用3%",
    "a@x.com (Google AI Pro) · work · Fix Login Bug",
]
LIMIT = "gemini-5h"


def _payload(name: str = "idle", /, **changes: object) -> dict[str, object]:
    """A real payload of agy 1.6.0 (`tests/fixtures/status`), with `changes` made to it."""
    payload: dict[str, object] = json.loads((STATUS / f"{name}.json").read_text(encoding="utf-8"))
    payload.update(changes)
    return payload


def _show(payload: object, native: str = "", color: bool = False) -> list[str]:
    argv = ["agy-hud.py", native] if native else ["agy-hud.py"]
    text = hud.run(argv, json.dumps(payload).encode(), {} if color else {"NO_COLOR": "1"})
    return text.splitlines()


def _cells(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _limits(**remaining: float | tuple[float, int]) -> dict[str, object]:
    """Quota windows by agy's name: a share left, or (share left, seconds until the reset)."""
    quota: dict[str, object] = {}
    for key, value in remaining.items():
        share, resets = value if isinstance(value, tuple) else (value, 0)
        quota[key.replace("_", "-")] = {"remaining_fraction": share, "reset_in_seconds": resets}
    return quota


class ParseTest(unittest.TestCase):
    def test_only_a_json_object_is_a_status(self) -> None:
        for raw in (b"", b"{", b"[]", b'"idle"', b"3", b"\x80", b"\xff\xfe\x00"):
            self.assertIsNone(hud.parse(raw), raw)
        self.assertIsNotNone(hud.parse(b"{}"))
        self.assertIsNotNone(hud.parse("{}"))

    def test_fields_of_the_wrong_type_are_left_out(self) -> None:
        odd = {
            "quota": [],
            "context_window": {"used_percentage": True},
            "model": 3,
            "subagents": {"a": 1},
            "email": 5,
            "plan_tier": None,
            "terminal_width": "wide",
            "agent_state": 7,
        }
        self.assertEqual(_show(odd), [])

    def test_numbers_that_are_not_finite_are_left_out(self) -> None:
        window = '{"remaining_fraction": Infinity}'
        status = hud.parse(
            f'{{"context_window": {{"used_percentage": NaN}}, "quota": {{"gemini-5h": {window}}}}}'
        )
        assert status is not None
        self.assertEqual((status.context_used, status.windows), (None, []))


class ActivityTest(unittest.TestCase):
    def _activity(self, payload: dict[str, object]) -> hud.Activity | None:
        status = hud.parse(json.dumps(payload))
        assert status is not None
        return status.activity

    def test_each_real_payload_is_told_apart(self) -> None:
        expected = {
            "starting": hud.Activity.STARTING,
            "idle": hud.Activity.IDLE,
            "working": hud.Activity.WORKING,
            "confirm": hud.Activity.CONFIRM,
            "question": hud.Activity.INPUT,
            "review": hud.Activity.REVIEW,
            "subagents": hud.Activity.WORKING,
            "subagent_idle": hud.Activity.SUBAGENT,
        }
        for name, activity in expected.items():
            self.assertEqual(self._activity(_payload(name)), activity, name)

    def test_an_error_stands_before_everything_else(self) -> None:
        for extra in ({}, {"tool_confirmation_pending": True}):
            payload = _payload("confirm", agent_state="error", **extra)
            self.assertEqual(self._activity(payload), hud.Activity.ERROR)

    def test_only_subagents_that_run_count(self) -> None:
        finished = [{"name": "a", "status": "done"}, "x", 3]
        self.assertEqual(self._activity(_payload(subagents=finished)), hud.Activity.IDLE)

    def test_a_payload_that_does_not_say_claims_no_activity(self) -> None:
        payload = _payload()
        del payload["agent_state"]
        self.assertIsNone(self._activity(payload))
        self.assertTrue(_show(payload)[0].startswith("5小时"))


class RenderTest(unittest.TestCase):
    def test_an_idle_session(self) -> None:
        self.assertEqual(_show(_payload()), IDLE)

    def test_each_state_names_itself_first(self) -> None:
        badges = {
            "starting": "◌ 启动中",
            "working": "● 运行中",
            "confirm": "⚑ 待确认",
            "question": "⚑ 待输入",
            "review": "⚑ 待评审",
            "subagents": "● 运行中 子代理×1",
            "subagent_idle": "● 子代理×1 运行中",
        }
        for name, badge in badges.items():
            self.assertEqual(_show(_payload(name))[0].split(" · ")[0], badge, name)

    def test_the_context_is_left_out_while_the_payload_has_none(self) -> None:
        payload = _payload()
        del payload["context_window"]
        self.assertNotIn("上下文", _show(payload)[0])

    def test_colour_only_adds_escape_sequences(self) -> None:
        coloured = _show(_payload("confirm"), color=True)
        self.assertEqual([_SGR.sub("", line) for line in coloured], _show(_payload("confirm")))
        # What waits for the user stands out.
        self.assertIn("\x1b[33;1m⚑ 待确认\x1b[0m", coloured[0])

    def test_a_limit_nearly_used_up_is_red_and_a_full_one_green(self) -> None:
        quota = _limits(gemini_5h=(0.1, 60), gemini_weekly=0.9)
        first = _show(_payload(quota=quota), color=True)[0]
        self.assertIn("\x1b[31m█\x1b[0m", first)
        self.assertIn("\x1b[32m███████\x1b[0m", first)

    def test_countdowns_use_the_two_largest_units(self) -> None:
        for seconds, shown in (
            (30, "↻1分"),
            (3600, "↻1时00分"),
            (7380, "↻2时03分"),
            (90000, "↻1天1时"),
        ):
            first = _show(_payload(quota=_limits(gemini_5h=(0.5, seconds))))[0]
            self.assertIn(shown, first)
        self.assertNotIn("↻", _show(_payload(quota=_limits(gemini_5h=0.5)))[0])

    def test_shares_outside_zero_to_one_are_held_to_it(self) -> None:
        payload = _payload(
            quota=_limits(gemini_5h=1.7, gemini_weekly=-0.2),
            context_window={"used_percentage": 250},
        )
        first = _show(payload)[0]
        for shown in ("剩100%", "剩0%", "已用100%"):
            self.assertIn(shown, first)


class QuotaFamilyTest(unittest.TestCase):
    def _first(self, **changes: object) -> str:
        quota = _limits(gemini_5h=0.2, gemini_weekly=0.3, **{"3p_5h": 0.7, "3p_weekly": 0.9})
        return _show(_payload(quota=quota, **changes))[0]

    def test_a_gemini_model_shows_the_gemini_limits(self) -> None:
        first = self._first()
        self.assertIn("剩20%", first)
        self.assertNotIn("剩70%", first)

    def test_another_model_shows_the_limits_it_shares(self) -> None:
        first = self._first(model={"id": "Claude Sonnet 4.5 (Thinking)"})
        self.assertIn("剩70%", first)
        self.assertIn("剩90%", first)
        self.assertNotIn("剩20%", first)

    def test_the_other_family_is_shown_when_only_it_is_listed(self) -> None:
        quota = _limits(**{"3p_5h": 0.7})
        self.assertIn("5小时 ██████░░ 剩70%", _show(_payload(quota=quota))[0])

    def test_a_window_the_payload_lacks_is_skipped(self) -> None:
        first = _show(_payload(quota=_limits(gemini_weekly=0.3)))[0]
        self.assertIn("每周", first)
        self.assertNotIn("5小时", first)


class FitTest(unittest.TestCase):
    def test_a_narrow_terminal_loses_segments_from_the_end(self) -> None:
        for width in (120, 100, 80, 60, 40, 20, 5, 1):
            for line in _show(_payload(terminal_width=width)):
                self.assertLessEqual(_cells(line), max(width - 1, 0), (width, line))
        eighty = _show(_payload(terminal_width=80))[0]
        self.assertIn("每周", eighty)  # the quota stays when the context goes
        self.assertNotIn("上下文", eighty)
        self.assertNotIn("每周", _show(_payload(terminal_width=60))[0])

    def test_a_width_the_payload_does_not_give_is_taken_as_100(self) -> None:
        payload = _payload()
        del payload["terminal_width"]
        self.assertEqual(_show(payload), IDLE)

    def test_a_long_title_is_cut_to_what_is_left(self) -> None:
        second = _show(_payload(conversation_title="长" * 80))[1]
        self.assertTrue(second.endswith("…"))
        self.assertLessEqual(_cells(second), 119)

    def test_no_room_for_a_readable_title_means_none(self) -> None:
        self.assertEqual(
            _show(_payload(terminal_width=36)), ["○ 空闲", "a@x.com (Google AI Pro) · work"]
        )

    def test_with_nothing_else_to_say_the_two_lines_become_one(self) -> None:
        payload = _payload(quota={}, context_window={})
        self.assertEqual(
            _show(payload), ["○ 空闲 · a@x.com (Google AI Pro) · work · Fix Login Bug"]
        )


class NativeIndicatorTest(unittest.TestCase):
    def test_what_agy_shows_itself_is_not_repeated(self) -> None:
        self.assertEqual(
            _show(_payload(), native="context,quota"),
            ["○ 空闲 · a@x.com (Google AI Pro) · work · Fix Login Bug"],
        )

    def test_the_context_alone_can_be_agys(self) -> None:
        self.assertEqual(
            _show(_payload(), native="context")[0],
            IDLE[0].removesuffix(" · 上下文 ░░░░░░░░ 已用3%"),
        )

    def test_the_reset_indicator_covers_the_quota_too(self) -> None:
        self.assertEqual(_show(_payload(), native="reset")[0], "○ 空闲 · 上下文 ░░░░░░░░ 已用3%")


class UntrustedTextTest(unittest.TestCase):
    def test_control_characters_from_the_payload_never_reach_the_terminal(self) -> None:
        hostile = "a\x1b[2J\x1b]0;pwn\x07b\u202ec\u200bd\r\n\x00"
        payload = _payload(
            conversation_title=hostile, email=hostile, cwd=f"/x/{hostile}", plan_tier=hostile
        )
        for color in (False, True):
            lines = _show(payload, color=color)
            shown = _SGR.sub("", "".join(lines))
            self.assertEqual([ch for ch in shown if not ch.isprintable()], [], color)


class BranchTest(TempDirTestCase):
    def _repo(self, head: str | None) -> Path:
        git = self.tmp / "repo" / ".git"
        git.mkdir(parents=True)
        if head is not None:
            (git / "HEAD").write_text(head, encoding="utf-8")
        return git.parent

    def _where(self, folder: Path) -> str:
        return _show(_payload(cwd=str(folder), terminal_width=400))[1]

    def test_the_branch_is_read_from_head(self) -> None:
        folder = self._repo("ref: refs/heads/feat/x\n") / "pkg" / "src"
        folder.mkdir(parents=True)
        self.assertIn("src (feat/x)", self._where(folder))

    def test_a_detached_head_shows_a_short_hash(self) -> None:
        repo = self._repo("0123456789abcdef0123456789abcdef01234567\n")
        self.assertIn("repo (0123456)", self._where(repo))

    def test_a_linked_worktree_points_to_its_git_directory(self) -> None:
        git = self.tmp / "main.git" / "worktrees" / "w"
        git.mkdir(parents=True)
        (git / "HEAD").write_text("ref: refs/heads/side\n", encoding="utf-8")
        tree = self.tmp / "tree"
        tree.mkdir()
        (tree / ".git").write_text(f"gitdir: {git}\n", encoding="utf-8")
        self.assertIn("tree (side)", self._where(tree))

    def test_without_a_repository_or_a_head_there_is_no_branch(self) -> None:
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertIn("plain", self._where(plain))
        self.assertNotIn("plain (", self._where(plain))
        self.assertNotIn("repo (", self._where(self._repo(None)))


class ProgramTest(unittest.TestCase):
    """The program as agy runs it: a bare interpreter and the payload on stdin."""

    def _run(self, payload: bytes, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-I", "-S", hud.__file__, *args],
            input=payload,
            capture_output=True,
            check=False,
            env={**os.environ, "NO_COLOR": "1"},
        )

    def test_it_prints_the_lines_as_utf8(self) -> None:
        done = self._run((STATUS / "idle.json").read_bytes())
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertEqual(done.stdout.decode("utf-8").splitlines(), IDLE)

    def test_input_that_is_no_status_shows_nothing_and_fails_quietly(self) -> None:
        for raw in (b"", b"not json", b"\xff\xfe", b"[1]"):
            done = self._run(raw)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""), raw)

    def test_the_indicators_of_agy_come_as_the_first_argument(self) -> None:
        done = self._run((STATUS / "idle.json").read_bytes(), "context,quota")
        self.assertEqual(
            done.stdout.decode("utf-8").splitlines(),
            ["○ 空闲 · a@x.com (Google AI Pro) · work · Fix Login Bug"],
        )


class StandaloneTest(unittest.TestCase):
    # `typing`, `dataclasses` and `subprocess` add 7 to 15 ms each to a start-up of 17 ms (measured
    # with `python -I -S`), and the HUD starts on every status update.
    ALLOWED = frozenset(
        {"__future__", "collections.abc", "contextlib", "enum", "json", "math", "os", "pathlib"}
        | {"re", "sys", "unicodedata"}
    )

    def test_it_imports_only_what_keeps_its_start_up_short(self) -> None:
        tree = ast.parse(Path(hud.__file__).read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        self.assertLessEqual(imported, self.ALLOWED)


if __name__ == "__main__":
    unittest.main()
