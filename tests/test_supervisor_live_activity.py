"""A session's status file shows what agy says it does, while the supervisor runs it."""

from __future__ import annotations

import sys
import unittest
from unittest import mock

from agylib.session_status import SessionStatus
from tests.scenario import Scenario
from tests.support import recorded_status


@unittest.skipIf(sys.platform == "win32", "the helper is a POSIX shell script")
class LiveActivityTest(unittest.TestCase):
    def test_what_agy_says_it_does_reaches_the_status_file(self) -> None:
        seen: list[tuple[str, int]] = []
        write = SessionStatus._write

        def record(status: SessionStatus) -> None:
            write(status)
            seen.append((status.activity, status.subagents))

        payload = recorded_status("subagent_idle", email="a@x.com")
        s = Scenario(
            self,
            [{"status_payload": payload, "exit_after": 0.6}],
            anchor="a@x.com",
            live=True,
        )
        with mock.patch.object(SessionStatus, "_write", record):
            code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertIn(("subagent", 1), seen)


if __name__ == "__main__":
    unittest.main()
