"""The guard hook: who gets warned, how often, and that it can never hold agy up."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Iterator, Mapping
from pathlib import Path
from unittest import mock

from agylib import guard
from agylib.guard import AgyProcess
from agylib.journal import Journal

STARTED = "Tue Nov 17 16:21:48 2026"
PAYLOAD = json.dumps({"hookEventName": "PreInvocation", "conversationId": "abc-123"})


def agy(
    pid: int = 100,
    started: str = STARTED,
    interactive: bool = True,
    args: tuple[str, ...] = (),
) -> AgyProcess:
    return AgyProcess(pid, started, interactive, args)


class Workspace:
    """A marker directory and a journal that live (and die) in a temp dir."""

    def __init__(self, root: Path) -> None:
        self.markers = root / "guard"
        self.journal_file = root / "events.log"
        self.journal = Journal(self.journal_file, notifier=lambda _message: None)

    def respond(self, process: AgyProcess | None, payload: str = PAYLOAD) -> str:
        return guard.respond(payload, process, self.markers, self.journal)

    def logged(self) -> str:
        return self.journal_file.read_text(encoding="utf-8") if self.journal_file.exists() else ""


@contextlib.contextmanager
def workspace() -> Iterator[Workspace]:
    with tempfile.TemporaryDirectory() as tmp:
        yield Workspace(Path(tmp))


def warning_in(reply: str) -> str:
    """The text of the single error row a warning reply carries."""
    decoded: dict[str, list[dict[str, dict[str, str]]]] = json.loads(reply)
    (step,) = decoded["injectSteps"]
    return step["errorMessage"]["userMessage"]


class RespondTest(unittest.TestCase):
    def test_a_plain_interactive_session_is_warned_with_the_command_that_resumes_it(self) -> None:
        with workspace() as ws:
            reply = ws.respond(agy())
        text = warning_in(reply)
        self.assertIn("未受监管", text)
        self.assertIn("agy --conversation=abc-123", text)
        self.assertIn("agy-auto --status", text)

    def test_the_reply_only_shows_a_row_and_lets_the_model_call_proceed(self) -> None:
        with workspace() as ws:
            decoded: dict[str, object] = json.loads(ws.respond(agy()))
        # `terminationBehavior: terminate` would stop the turn; the user still has to be served.
        self.assertEqual(list(decoded), ["injectSteps"])

    def test_each_agy_process_is_warned_once(self) -> None:
        with workspace() as ws:
            first, second = ws.respond(agy()), ws.respond(agy())
        self.assertIn("injectSteps", first)
        self.assertEqual(second, "{}")

    def test_another_agy_is_warned_even_when_it_reuses_a_dead_ones_pid(self) -> None:
        with workspace() as ws:
            ws.respond(agy(pid=100, started=STARTED))
            later = ws.respond(agy(pid=100, started="Tue Nov 17 19:02:11 2026"))
            other_pid = ws.respond(agy(pid=101))
        self.assertIn("injectSteps", later)
        self.assertIn("injectSteps", other_pid)

    def test_print_mode_subcommands_and_terminal_less_runs_are_never_touched(self) -> None:
        cases = (
            agy(args=("-p", "hello")),
            agy(args=("--print", "hello")),
            agy(args=("mcp", "list")),
            agy(args=("--version",)),
            agy(interactive=False),
        )
        for process in cases:
            with (
                self.subTest(args=process.args, interactive=process.interactive),
                workspace() as ws,
            ):
                self.assertEqual(ws.respond(process), "{}")
                self.assertFalse(ws.markers.exists())

    def test_a_hook_run_outside_any_agy_is_silent(self) -> None:
        with workspace() as ws:
            self.assertEqual(ws.respond(None), "{}")
            self.assertFalse(ws.markers.exists())

    def test_a_payload_without_a_conversation_still_warns_with_a_generic_command(self) -> None:
        for payload in ("{}", "not json", "[]", '{"conversationId": 7}'):
            with self.subTest(payload=payload), workspace() as ws:
                text = warning_in(ws.respond(agy(), payload))
                self.assertIn("`agy`", text)
                self.assertNotIn("--conversation", text)

    def test_the_warning_is_journaled_without_a_desktop_alert(self) -> None:
        alerts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = Journal(root / "events.log", notifier=alerts.append)
            guard.respond(PAYLOAD, agy(pid=4242), root / "guard", journal)
            logged = (root / "events.log").read_text(encoding="utf-8")
        self.assertIn("pid 4242 未受监管", logged)
        self.assertEqual(alerts, [])

    def test_markers_of_long_gone_sessions_are_pruned(self) -> None:
        with workspace() as ws:
            ws.respond(agy(pid=100))
            (old,) = ws.markers.iterdir()
            ancient = time.time() - guard._MARKER_MAX_AGE_SECONDS - 60
            os.utime(old, (ancient, ancient))
            ws.respond(agy(pid=101))
            remaining = [marker.name for marker in ws.markers.iterdir()]
        self.assertEqual(len(remaining), 1)
        self.assertTrue(remaining[0].startswith("101-"))


Ps = subprocess.CompletedProcess[str] | OSError


def ps_row(parent: int, tty: str, command: str) -> subprocess.CompletedProcess[str]:
    """What `ps -o ppid=,tty=,lstart=,command= -p <pid>` prints for one process."""
    return subprocess.CompletedProcess(
        ["ps"], 0, stdout=f"{parent:>6} {tty:<8} {STARTED} {command}\n"
    )


@unittest.skipIf(sys.platform == "win32", "POSIX ps ancestor lookup")
class FindAgyTest(unittest.TestCase):
    def find(self, tree: Mapping[int, Ps], start: int) -> AgyProcess | None:
        gone = subprocess.CompletedProcess(["ps"], 1, stdout="")

        def fake_ps(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            outcome = tree.get(int(command[-1]), gone)
            if isinstance(outcome, OSError):
                raise outcome
            return outcome

        with mock.patch("agylib.guard.subprocess.run", side_effect=fake_ps):
            return guard.find_agy(start)

    def test_the_hook_finds_the_agy_above_its_shell(self) -> None:
        tree = {
            30: ps_row(20, "ttys001", "sh -c [ -x ~/.local/bin/agy-auto-guard ]"),
            20: ps_row(10, "ttys001", "/Users/u/.local/bin/agy --model m -c"),
            10: ps_row(1, "ttys001", "-zsh"),
        }
        expected = AgyProcess(20, STARTED, True, ("--model", "m", "-c"))
        self.assertEqual(self.find(tree, 30), expected)

    def test_an_agy_without_a_terminal_is_not_interactive(self) -> None:
        tree = {30: ps_row(20, "??", "sh"), 20: ps_row(1, "??", "agy mic-serve")}
        self.assertEqual(self.find(tree, 30), AgyProcess(20, STARTED, False, ("mic-serve",)))

    def test_a_chain_without_agy_ends_at_init(self) -> None:
        tree = {30: ps_row(20, "ttys001", "sh"), 20: ps_row(1, "ttys001", "vim")}
        self.assertIsNone(self.find(tree, 30))

    def test_a_process_that_mentions_agy_is_not_agy(self) -> None:
        self.assertIsNone(self.find({30: ps_row(1, "ttys001", "vim agy.txt")}, 30))

    def test_an_unreadable_process_table_means_no_answer(self) -> None:
        garbage = subprocess.CompletedProcess(["ps"], 0, stdout="no such process\n")
        self.assertIsNone(self.find({30: OSError("ps missing")}, 30))
        self.assertIsNone(self.find({30: garbage}, 30))
        self.assertIsNone(self.find({}, 30))

    def test_the_ps_calls_share_one_time_budget(self) -> None:
        # Each call gets only what is left, so stuck `ps` calls cannot add up past the budget.
        timeouts: list[float] = []

        def slow_ps(command: list[str], **kwargs: float) -> subprocess.CompletedProcess[str]:
            timeouts.append(kwargs["timeout"])
            return ps_row(int(command[-1]) - 1, "ttys001", "sh")

        clock = iter([0.0, 0.5, 1.5, 2.5, 3.5])
        with (
            mock.patch("agylib.guard.subprocess.run", side_effect=slow_ps),
            mock.patch("agylib.guard.time.monotonic", side_effect=lambda: next(clock)),
        ):
            self.assertIsNone(guard.find_agy(30))
        # Budget 3.0 minus 0.5, 1.5 and 2.5 elapsed; at 3.5 nothing is left, so no fourth call.
        self.assertEqual(timeouts, [2.5, 1.5, 0.5])

    def test_a_parent_loop_cannot_spin_forever(self) -> None:
        tree = {30: ps_row(31, "ttys001", "sh"), 31: ps_row(30, "ttys001", "sh")}
        self.assertIsNone(self.find(tree, 30))


class RunTest(unittest.TestCase):
    def run_guard(self, find_agy: mock.Mock, stdin: str = PAYLOAD) -> tuple[int, str, str]:
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = Journal(root / "events.log", notifier=lambda _message: None)
            with (
                mock.patch("agylib.guard.Journal", return_value=journal),
                mock.patch("agylib.guard.GUARD_DIR", root / "guard"),
                mock.patch("agylib.guard.find_agy", find_agy),
                mock.patch("sys.stdin", io.StringIO(stdin)),
                contextlib.redirect_stdout(out),
            ):
                code = guard.run()
            journal_file = root / "events.log"
            logged = journal_file.read_text(encoding="utf-8") if journal_file.exists() else ""
        return code, out.getvalue(), logged

    def test_the_reply_goes_to_stdout_as_one_json_document(self) -> None:
        code, out, _ = self.run_guard(mock.Mock(return_value=agy()))
        self.assertEqual(code, 0)
        self.assertIn("agy --conversation=abc-123", warning_in(out))

    def test_any_failure_still_answers_an_empty_object_and_is_journaled(self) -> None:
        code, out, logged = self.run_guard(mock.Mock(side_effect=RuntimeError("boom")))
        self.assertEqual((code, out.strip()), (0, "{}"))
        self.assertIn("boom", logged)

    def test_a_session_to_leave_alone_gets_an_empty_object(self) -> None:
        code, out, _ = self.run_guard(mock.Mock(return_value=agy(args=("-p", "x"))))
        self.assertEqual((code, out.strip()), (0, "{}"))


if __name__ == "__main__":
    unittest.main()
