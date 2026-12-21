"""The hook's answer to a command typed in a session, and that nothing else is answered."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from collections.abc import Callable, Mapping
from pathlib import Path

from agylib import hooks
from agylib.errors import UserFacingError
from agylib.events import SwapRequest, parse_session_event
from agylib.inline_accounts import Roster
from agylib.inline_doctor import Health
from agylib.inline_hook import respond
from agylib.journal import Journal
from agylib.stats_query import Period, Query
from tests.inline_env import A, B, InlineTestCase
from tests.quota_figures import ok
from tests.test_inline_view import plain
from tests.test_user_copy import CJK, JARGON

BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
HEALTHY = Health(hook_problem=None, hud_on=True, title_on=True, proxy="")
MODEL = "gemini-3.8-flash-high"


def event(text: str, **fields: object) -> str:
    """A PreInvocation payload as agy writes it, for the first model call of a turn."""
    payload = {
        "conversationId": "conv-1",
        "hookEventName": "PreInvocation",
        "invocationNum": 0,
        "lastUserInput": text,
        "modelName": MODEL,
        **fields,
    }
    return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def shown(reply: str) -> str:
    """The text the reply puts in front of the user, after checking its shape."""
    parsed = json.loads(reply)
    assert parsed["terminationBehavior"] == "terminate"
    (step,) = parsed["injectSteps"]
    text = step["errorMessage"]["userMessage"]
    assert isinstance(text, str)
    return plain(text)


class RespondTest(InlineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.events_file = self.tmp / "events.jsonl"
        self.environ = {hooks.EVENTS_ENV: str(self.events_file), hooks.ACCOUNT_ENV: A}
        self.journal = Journal(self.tmp / "journal.log", lambda _message: None)
        self.health = HEALTHY
        self.reports: list[Query] = []

    def stats(self, query: Query) -> str:
        """Stands in for the usage report: it only notes what was asked."""
        self.reports.append(query)
        return f"用量报告：{query.period.value}"

    def respond(
        self,
        raw: str,
        environ: Mapping[str, str] | None = None,
        roster: Callable[[], Roster] | None = None,
        stats: Callable[[Query], str] | None = None,
    ) -> str | None:
        return respond(
            raw,
            self.environ if environ is None else environ,
            roster or self.roster,
            lambda: self.health,
            self.journal,
            stats or self.stats,
            self.weights_file,
        )

    def journal_text(self) -> str:
        return (self.tmp / "journal.log").read_text(encoding="utf-8")

    def say(self, text: str) -> str:
        reply = self.respond(event(text))
        assert reply is not None, text
        return shown(reply)

    def test_what_is_no_command_of_ours_is_left_alone(self) -> None:
        for text in ("hello", "/model", "/usage", "/my-skill go", "", "run /swap"):
            with self.subTest(text=text):
                self.assertIsNone(self.respond(event(text)))

    def test_what_is_no_first_call_of_a_hook_event_is_left_alone(self) -> None:
        # The calls after the first of a turn carry the same user message again.
        later = event("/swap", invocationNum=1)
        stop = event("/swap", hookEventName="Stop")
        for raw in ("", "not json", "[]", "null", later, stop, '{"lastUserInput":"/swap"}'):
            with self.subTest(raw=raw[:30]):
                self.assertIsNone(self.respond(raw))

    def test_a_message_that_is_not_text_is_left_alone(self) -> None:
        self.assertIsNone(self.respond(event("/swap", lastUserInput=7)))

    def test_the_reply_ends_the_turn_with_the_answer_as_an_error_row(self) -> None:
        reply = self.respond(event("/doctor"))
        assert reply is not None
        parsed = json.loads(reply)
        self.assertEqual(parsed["terminationBehavior"], "terminate")
        self.assertEqual(list(parsed["injectSteps"][0]), ["errorMessage"])
        # Plain ASCII on the wire: it does not depend on the encoding of the hook's stdout.
        self.assertTrue(reply.isascii())

    def test_the_list_of_accounts_is_answered(self) -> None:
        self.put_quota(B, ok(gw=64))
        reply = self.say("/swap")
        for email in (A, B):
            self.assertIn(email, reply)
        self.assertIn("64%", reply)
        self.assertEqual(self.say("/accounts"), reply)

    def test_a_swap_is_left_for_the_supervisor_in_the_sessions_event_file(self) -> None:
        reply = self.say("/swap 2")
        self.assertIn(B, reply)
        (line,) = self.events_file.read_text(encoding="utf-8").splitlines()
        self.assertEqual(parse_session_event(line), SwapRequest("conv-1", MODEL, B))

    def test_the_words_of_agy_bar_for_the_list_list_and_never_move_the_session(self) -> None:
        listed = self.say("/swap")
        for text in ("/swap ls", "/swap list", "/swap status", "/swap ?", "/agy-bar swap ls"):
            with self.subTest(text=text):
                self.assertEqual(self.say(text), listed)
        self.assertFalse(self.events_file.exists())

    def test_next_is_left_to_the_supervisor_as_the_best_account_like_auto(self) -> None:
        self.assertEqual(self.say("/swap next"), self.say("/swap auto"))
        for line in self.events_file.read_text(encoding="utf-8").splitlines():
            self.assertEqual(parse_session_event(line), SwapRequest("conv-1", MODEL, ""))

    def test_the_prefixed_commands_of_agy_bar_are_answered_the_same(self) -> None:
        self.assertEqual(self.say("/agy-bar swap 2"), self.say("/swap 2"))
        self.assertEqual(self.say("/agy-bar doctor"), self.say("/doctor"))

    def test_the_session_is_told_apart_by_the_environment_agy_auto_gave_it(self) -> None:
        self.assertIn("监管：账号 a@x.com", self.say("/doctor"))
        plain_session = self.respond(event("/doctor"), {})
        assert plain_session is not None
        self.assertIn("没有受 agy管家 监管", shown(plain_session))
        one_shot = self.respond(event("/doctor"), {hooks.PASSTHROUGH_ENV: "1"})
        assert one_shot is not None
        self.assertIn("一次性运行", shown(one_shot))

    def test_a_weight_is_set(self) -> None:
        self.assertIn("80", self.say("/weight 2 80"))
        self.assertEqual(self.say("/swap weight 2 80"), self.say("/weight b@x.com 80"))
        self.assertEqual(json.loads(self.weights_file.read_text(encoding="utf-8")), {B: 80})

    def test_the_usage_report_asked_for_is_the_one_shown(self) -> None:
        self.assertEqual(self.say("/stats"), "用量报告：7d")
        self.assertEqual(self.say("/stats today --model neon"), "用量报告：today")
        self.assertEqual(self.say("/agy-bar stats 30d"), "用量报告：30d")
        self.assertEqual(
            self.reports,
            [Query(), Query(period=Period.TODAY, model="neon"), Query(period=Period.MONTH)],
        )

    def test_a_usage_report_asked_for_the_wrong_way_is_told_the_right_way_and_not_made(
        self,
    ) -> None:
        self.assertIn("写法不对，应该是：/stats [today|7d|30d|all]", self.say("/stats yesterday"))
        self.assertEqual(self.reports, [])

    def test_a_usage_report_that_cannot_be_made_is_said_so_and_never_falls_through(self) -> None:
        def broken(_query: Query) -> str:
            raise RuntimeError("database is locked")

        answered = self.respond(event("/stats"), stats=broken)
        assert answered is not None
        self.assertIn("没能处理这个命令", shown(answered))
        self.assertIn("database is locked", self.journal_text())

    def test_a_command_written_the_wrong_way_is_told_the_right_way(self) -> None:
        self.assertIn(
            "写法不对，应该是：/swap [序号 | 别名 | 邮箱片段 | auto]", self.say("/swap 1 2")
        )

    def test_a_failure_the_user_can_act_on_is_told_in_words(self) -> None:
        def refuse() -> Roster:
            raise UserFacingError("账号信息读不了", "details for the journal")

        answered = self.respond(event("/swap"), roster=refuse)
        assert answered is not None
        self.assertEqual(shown(answered), "✗ 账号信息读不了")
        self.assertIn("details for the journal", self.journal_text())

    def test_whatever_goes_wrong_a_command_never_falls_through_to_the_model(self) -> None:
        def crash() -> Roster:
            raise RuntimeError("keychain exploded")

        answered = self.respond(event("/swap"), roster=crash)
        assert answered is not None
        self.assertIn("没能处理这个命令", shown(answered))
        self.assertIn("keychain exploded", self.journal_text())

    def test_nothing_a_user_reads_is_technical_or_in_another_language(self) -> None:
        self.put_quota(B, ok())
        for text in (
            "/swap",
            "/swap 2",
            "/swap auto",
            "/swap ls",
            "/swap refresh",
            "/swap 9",
            "/swap 1 2",
            "/weight 2 80",
            "/weight 2 many",
            "/doctor",
            "/stats yesterday",
            "/agy-bar",
        ):
            with self.subTest(text=text):
                reply = self.say(text)
                self.assertIsNone(JARGON.search(reply), reply)
                self.assertIsNotNone(CJK.search(reply), reply)


class InlineEntryTest(InlineTestCase):
    """`agy-auto --inline` as the hook runs it, on a machine with nothing set up."""

    @unittest.skipIf(sys.platform == "win32", "POSIX hook entry")
    def test_the_entry_answers_our_commands_and_stays_silent_for_others(self) -> None:
        env = {key: value for key, value in os.environ.items() if key != hooks.EVENTS_ENV}
        env["HOME"] = str(self.tmp)

        def run(text: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(BIN_DIR / "agy-auto"), "--inline"],
                input=event(text),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

        answered = run("/swap")
        self.assertEqual((answered.returncode, answered.stderr), (0, ""))
        self.assertIn("还没有添加账号", shown(answered.stdout))
        stats = run("/stats")
        self.assertEqual((stats.returncode, stats.stderr), (0, ""))
        self.assertIn("还没有找到 agy 的用量记录", shown(stats.stdout))
        ignored = run("/model")
        self.assertEqual((ignored.returncode, ignored.stdout, ignored.stderr), (1, "", ""))

    def test_the_entry_does_not_load_the_supervisor(self) -> None:
        code = (
            "import runpy, sys\n"
            "sys.argv = ['agy-auto', '--inline']\n"
            "try:\n"
            f"    runpy.run_path({str(BIN_DIR / 'agy-auto')!r}, run_name='__main__')\n"
            "except SystemExit:\n"
            "    pass\n"
            "print('agylib.cli_auto' in sys.modules, 'agylib.supervisor' in sys.modules,"
            " file=sys.stderr)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            input=event("/model"),
            env={**os.environ, "HOME": str(self.tmp)},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.stderr.strip(), "False False")


if __name__ == "__main__":
    unittest.main()
