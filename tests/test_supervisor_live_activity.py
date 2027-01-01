"""A session's status file shows what agy says of it, while the supervisor runs it."""

from __future__ import annotations

import sys
import unittest
from unittest import mock

from agylib.session_status import ContextUsage, SessionStatus
from tests.scenario import Scenario
from tests.support import recorded_status


@unittest.skipIf(sys.platform == "win32", "the helper is a POSIX shell script")
class LiveActivityTest(unittest.TestCase):
    def test_what_agy_says_of_the_session_reaches_the_status_file(self) -> None:
        seen: list[tuple[str, int, ContextUsage | None]] = []
        write = SessionStatus._write

        def record(status: SessionStatus) -> None:
            write(status)
            seen.append((status.activity, status.subagents, status.context))

        payload = recorded_status(
            "subagent_idle",
            email="a@x.com",
            context_window={
                "total_input_tokens": 15_049,
                "context_window_size": 1_048_576,
                "used_percentage": 15_049 / (512_000 / 100),
                "current_usage": {
                    "input_tokens": 15_049,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                },
            },
        )
        s = Scenario(
            self,
            [{"status_payload": payload, "exit_after": 0.6}],
            anchor="a@x.com",
            live=True,
        )
        with mock.patch.object(SessionStatus, "_write", record):
            code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertIn(("subagent", 1, ContextUsage(15_049, 512_000, 1_048_576)), seen)


if __name__ == "__main__":
    unittest.main()
