from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agylib.events import (
    EventTail,
    StopEvent,
    SwapRequest,
    Verdict,
    classify,
    connection_problem_of,
    parse_event,
    parse_session_event,
    reset_hint,
    reset_seconds,
    swap_request_line,
)
from tests.support import FIXTURES

# Stop payloads captured from the real agy hook (see tests/fixtures): the account's own limit
# and the one its Claude and GPT models share.
REAL_LINE = (FIXTURES / "stop_quota_payload.json").read_text(encoding="utf-8").strip()
THIRD_PARTY_LINE = (FIXTURES / "stop_third_party_payload.json").read_text(encoding="utf-8").strip()


def _event(reason: str = "ERROR", error: str = "") -> StopEvent:
    return StopEvent("conv-1", "gemini-3.8-flash-high", reason, error)


class ParseTest(unittest.TestCase):
    def test_real_payload(self) -> None:
        event = parse_event(REAL_LINE)
        assert event is not None
        self.assertEqual(event.conversation_id, "2bc9bf0f-8f91-4eaa-8e8c-88801bcb8158")
        self.assertEqual(event.model_name, "gemini-3.8-flash-high")
        self.assertEqual(event.termination_reason, "ERROR")
        self.assertEqual(classify(event), Verdict.QUOTA)
        self.assertEqual(reset_hint(event.error), "33m32s")

    def test_real_third_party_payload(self) -> None:
        event = parse_event(THIRD_PARTY_LINE)
        assert event is not None
        self.assertEqual(event.model_name, "claude-opus-5-5-high")
        self.assertEqual(classify(event), Verdict.THIRD_PARTY)
        self.assertEqual(reset_hint(event.error), "4h59m45s")
        self.assertEqual(reset_seconds(event.error), 17985)

    def test_hook_flattening_does_not_change_the_event(self) -> None:
        pretty = json.dumps(json.loads(REAL_LINE), indent=2)
        flattened = pretty.replace("\n", " ")
        self.assertEqual(parse_event(flattened), parse_event(REAL_LINE))

    def test_non_events_are_dropped(self) -> None:
        for line in ("", "not json", "[]", "3", '{"hookEventName": "PreToolUse"}', "{}"):
            self.assertIsNone(parse_event(line), line)

    def test_missing_or_mistyped_fields_become_empty_strings(self) -> None:
        event = parse_event('{"hookEventName": "Stop", "conversationId": 7, "error": null}')
        self.assertEqual(event, StopEvent("", "", "", "", "", ""))

    def test_captures_user_input_and_transcript_path(self) -> None:
        event = parse_event(
            json.dumps(
                {
                    "hookEventName": "Stop",
                    "conversationId": "c1",
                    "lastUserInput": "检查左侧栏",
                    "transcriptPath": "/tmp/cli/brain/c1/.system_generated/logs/transcript.jsonl",
                    "fullyIdle": False,
                }
            )
        )
        assert event is not None
        self.assertEqual(event.last_user_input, "检查左侧栏")
        self.assertIn("/brain/c1/", event.transcript_path)
        self.assertFalse(event.fully_idle)


class SwapRequestTest(unittest.TestCase):
    def test_the_line_the_hook_writes_is_read_back(self) -> None:
        request = SwapRequest("conv-1", "gemini-3.8-flash-high", "小李@x.com")
        self.assertEqual(parse_session_event(swap_request_line(request)), request)

    def test_a_request_for_any_account_has_no_target(self) -> None:
        request = SwapRequest("conv-1", "gemini-3.8-flash-high")
        self.assertEqual(request.target, "")
        self.assertEqual(parse_session_event(swap_request_line(request)), request)

    def test_mistyped_fields_become_empty_strings(self) -> None:
        line = json.dumps({"hookEventName": "SwapRequest", "conversationId": 7, "target": None})
        self.assertEqual(parse_session_event(line), SwapRequest("", "", ""))

    def test_a_request_is_not_a_stop_event(self) -> None:
        self.assertIsNone(parse_event(swap_request_line(SwapRequest("conv-1", "m"))))

    def test_a_stop_event_is_still_one(self) -> None:
        self.assertEqual(parse_session_event(REAL_LINE), parse_event(REAL_LINE))

    def test_anything_else_is_dropped(self) -> None:
        for line in ("", "garbage", "[]", '{"hookEventName": "PreInvocation"}'):
            self.assertIsNone(parse_session_event(line), line)


class ClassifyTest(unittest.TestCase):
    QUOTA = (
        "generating and executing: RESOURCE_EXHAUSTED (code 429): Individual quota reached. "
        "Please upgrade your subscription to increase your limits. Resets in 33m32s."
    )

    THIRD_PARTY = (
        "generating and executing: RESOURCE_EXHAUSTED (code 429): Third-party quota reached. "
        "Please switch to Gemini models or upgrade your subscription to increase your limits. "
        "Resets in 4h59m45s."
    )

    AGY_1_6_THIRD_PARTY = (
        "generating and executing: transport error (ResourceExhausted, HTTP 429): "
        "5-hour third-party usage limit reached. Switch to Gemini models or wait for your "
        "limit to reset. Resets in 4h52m34s.: RESOURCE_EXHAUSTED (code 429): "
        "5-hour third-party usage limit reached. Switch to Gemini models or wait for your "
        "limit to reset. Resets in 4h52m34s."
    )

    def test_quota_error_is_actionable(self) -> None:
        self.assertEqual(classify(_event(error=self.QUOTA)), Verdict.QUOTA)

    def test_the_third_party_limit_is_told_apart_from_the_accounts_own(self) -> None:
        self.assertEqual(classify(_event(error=self.THIRD_PARTY)), Verdict.THIRD_PARTY)
        self.assertEqual(
            classify(_event(error=self.THIRD_PARTY.replace("Third-party", "third-PARTY"))),
            Verdict.THIRD_PARTY,
        )

    def test_the_agy_1_6_third_party_usage_limit_is_recognized(self) -> None:
        self.assertEqual(classify(_event(error=self.AGY_1_6_THIRD_PARTY)), Verdict.THIRD_PARTY)
        self.assertEqual(reset_seconds(self.AGY_1_6_THIRD_PARTY), 4 * 3600 + 52 * 60 + 34)
        weekly = self.AGY_1_6_THIRD_PARTY.replace("5-hour", "weekly")
        self.assertEqual(classify(_event(error=weekly)), Verdict.THIRD_PARTY)

    def test_reworded_quota_errors_are_recognized_by_signature_and_semantics(self) -> None:
        for error, verdict in (
            # Only the transport wrapper carries the error.
            (
                "generating and executing: transport error (ResourceExhausted, HTTP 429): "
                "5-hour third-party usage limit reached. Resets in 4h52m34s.",
                Verdict.THIRD_PARTY,
            ),
            # Spacing, case and window wording vary without affecting the verdict.
            (
                "resource_exhausted ( code 429 ) : Weekly Third-Party Usage Limit Reached. "
                "Resets in 70h12m.",
                Verdict.THIRD_PARTY,
            ),
            # A Claude / GPT hint in the text still names the shared limit.
            (
                "RESOURCE_EXHAUSTED (code 429): Claude usage limit reached. Resets in 4h52m34s.",
                Verdict.THIRD_PARTY,
            ),
            # Without a third-party hint the account's own limit is assumed; the model family
            # still picks Claude windows for Claude / GPT sessions.
            (
                "RESOURCE_EXHAUSTED (code 429): 5-hour usage limit reached. Resets in 4h52m34s.",
                Verdict.QUOTA,
            ),
            # A hyphenated usage-limit wording is still a quota error.
            (
                "RESOURCE_EXHAUSTED (code429): 5-hour third-party usage-limit reached.",
                Verdict.THIRD_PARTY,
            ),
            # A changed wording with a reset countdown still counts as an exhausted quota.
            (
                "RESOURCE_EXHAUSTED (code 429): 5-hour limit reached. resets in 4h52m34s.",
                Verdict.QUOTA,
            ),
        ):
            self.assertEqual(classify(_event(error=error)), verdict, error)

    def test_a_turn_cut_short_by_a_hook_is_told_apart(self) -> None:
        self.assertTrue(_event("TERMINAL_CUSTOM_HOOK").ended_by_hook)
        for reason in ("ERROR", "NO_TOOL_CALL", "USER_CANCELED", ""):
            self.assertFalse(_event(reason).ended_by_hook, reason)

    def test_only_errors_count(self) -> None:
        for reason in ("NO_TOOL_CALL", "USER_CANCELED", "MAX_INVOCATIONS", ""):
            for error in (self.QUOTA, self.THIRD_PARTY):
                self.assertEqual(classify(_event(reason, error)), Verdict.IGNORE, reason)

    def test_unrelated_errors_are_ignored(self) -> None:
        for error in (
            "",
            "generating and executing: UNAVAILABLE (code 503): No capacity available",
            "context deadline exceeded",
            "unexpected EOF",
        ):
            self.assertEqual(classify(_event(error=error)), Verdict.IGNORE, error)

    def test_other_quota_like_errors_raise_an_alarm_instead_of_a_switch(self) -> None:
        for error in (
            "RESOURCE_EXHAUSTED (code 429): Rate limit exceeded",
            "Quota exceeded for this project",
            "HTTP 429 too many requests",
        ):
            self.assertEqual(classify(_event(error=error)), Verdict.SUSPECT, error)

    def test_reset_hint(self) -> None:
        self.assertEqual(reset_hint("... Resets in 2h5m."), "2h5m")
        self.assertEqual(reset_hint("Resets in 45s"), "45s")
        self.assertIsNone(reset_hint("no hint"))
        self.assertIsNone(reset_hint("Resets in soon"))

    def test_reset_seconds_adds_up_every_part_of_the_hint(self) -> None:
        for error, seconds in (
            ("Resets in 4h59m45s.", 17985),
            ("... Resets in 33m32s.", 2012),
            ("Resets in 2h", 7200),
            ("Resets in 2h5m.", 7500),
            ("Resets in 45s", 45),
            ("Resets in 70h12m", 252720),
        ):
            self.assertEqual(reset_seconds(error), seconds, error)
        for error in ("no hint", "Resets in soon", "Resets in 2d3h"):
            self.assertIsNone(reset_seconds(error), error)

    def test_connection_problem_of_only_matches_error_turns(self) -> None:
        auth_err = "UNAUTHENTICATED (code 401): Request had invalid authentication credentials"
        net_err = 'Eligibility check failed: Post "https://...": EOF'
        self.assertEqual(connection_problem_of(_event(error=auth_err)), "auth")
        self.assertEqual(connection_problem_of(_event(error=net_err)), "network")
        self.assertIsNone(connection_problem_of(_event("NO_TOOL_CALL", auth_err)))
        self.assertIsNone(connection_problem_of(_event(error="unexpected EOF")))


class EventTailTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "events.jsonl"

    def _append(self, text: str) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(text)

    def test_missing_file_yields_nothing(self) -> None:
        self.assertEqual(EventTail(self.path).poll(), [])

    def test_each_event_is_delivered_once(self) -> None:
        tail = EventTail(self.path)
        self._append(REAL_LINE + "\n")
        self.assertEqual(len(tail.poll()), 1)
        self.assertEqual(tail.poll(), [])
        self._append(REAL_LINE + "\n" + REAL_LINE + "\n")
        self.assertEqual(len(tail.poll()), 2)

    def test_partial_line_waits_for_its_newline(self) -> None:
        tail = EventTail(self.path)
        self._append(REAL_LINE[:100])
        self.assertEqual(tail.poll(), [])
        self._append(REAL_LINE[100:] + "\n")
        events = tail.poll()
        self.assertEqual(
            [e.conversation_id for e in events], ["2bc9bf0f-8f91-4eaa-8e8c-88801bcb8158"]
        )

    def test_requests_and_stop_events_arrive_in_the_order_they_were_written(self) -> None:
        tail = EventTail(self.path)
        request = SwapRequest("conv-1", "m", "b@x.com")
        self._append(REAL_LINE + "\n" + swap_request_line(request) + "\n" + REAL_LINE + "\n")
        kinds = [type(event) for event in tail.poll()]
        self.assertEqual(kinds, [StopEvent, SwapRequest, StopEvent])

    def test_garbage_between_events_is_skipped(self) -> None:
        tail = EventTail(self.path)
        self._append("garbage\n" + REAL_LINE + "\n\n{broken\n")
        self.assertEqual(len(tail.poll()), 1)

    def test_requeued_events_precede_later_appends(self) -> None:
        tail = EventTail(self.path)
        second_line = REAL_LINE.replace("2bc9bf0f-8f91-4eaa-8e8c-88801bcb8158", "second-conv-id")
        third_line = REAL_LINE.replace("2bc9bf0f-8f91-4eaa-8e8c-88801bcb8158", "third-conv-id")
        self._append(REAL_LINE + "\n" + second_line + "\n")
        _first, second = tail.poll()
        tail.requeue([second])
        self._append(third_line + "\n")
        polled = tail.poll()
        self.assertEqual([e.conversation_id for e in polled], ["second-conv-id", "third-conv-id"])


if __name__ == "__main__":
    unittest.main()
