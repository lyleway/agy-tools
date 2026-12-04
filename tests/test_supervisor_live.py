"""A supervised session's quota reaches the cache through agy's status line."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from agylib.selection import Choice
from agylib.usage_cache import UsageCache
from tests.scenario import RESUME, Scenario, quota_event

PAYLOAD: dict[str, object] = json.loads(
    (Path(__file__).parent / "fixtures" / "status_payload.json").read_text(encoding="utf-8")
)


def _payload(email: str, fraction: float) -> dict[str, object]:
    limits = {name: dict(window) for name, window in dict(PAYLOAD["quota"]).items()}  # type: ignore[call-overload]
    limits["gemini-5h"]["remaining_fraction"] = fraction
    return {**PAYLOAD, "email": email, "quota": limits}


def _argv(launch: dict[str, object]) -> list[str]:
    argv = launch["argv"]
    assert isinstance(argv, list)
    return [str(token) for token in argv]


def _settings_of(launch: dict[str, object]) -> dict[str, dict[str, object]]:
    argv = _argv(launch)
    assert argv[0] == "--settings"
    settings: dict[str, dict[str, object]] = json.loads(argv[1])
    return settings


@unittest.skipIf(sys.platform == "win32", "the helper is a POSIX shell script")
class LiveSessionTest(unittest.TestCase):
    def _cached(self, s: Scenario, email: str) -> int | None:
        entry = UsageCache.load(s.cache_path).get(email)
        return entry.latest.quota.buckets["g5"].pct if entry else None

    def test_the_quota_agy_reports_reaches_the_cache_and_the_report_is_cleaned_up(self) -> None:
        s = Scenario(
            self, [{"status_payload": _payload("a@x.com", 0.38), "exit_after": 0.3}], live=True
        )
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual(self._cached(s, "a@x.com"), 38)
        self.assertFalse(s.live_file.exists())

    def test_without_a_status_line_of_the_user_the_helper_shows_nothing(self) -> None:
        s = Scenario(self, [{"status_payload": PAYLOAD, "exit_after": 0.3}], live=True)
        s.run()
        self.assertEqual(s.status_lines(), [{"stdout": "", "returncode": 0}])
        self.assertIs(_settings_of(s.launches()[0])["statusLine"]["stack_with_default"], True)

    def test_the_users_own_status_line_is_still_shown(self) -> None:
        s = Scenario(self, [{"status_payload": PAYLOAD, "exit_after": 0.3}], live=True)
        s.user_settings.write_text(
            json.dumps({"statusLine": {"command": "cat >/dev/null; echo mine", "padding": 1}}),
            encoding="utf-8",
        )
        s.run()
        self.assertEqual(s.status_lines(), [{"stdout": "mine\n", "returncode": 0}])
        line = _settings_of(s.launches()[0])["statusLine"]
        self.assertEqual(line["padding"], 1)
        self.assertNotIn("stack_with_default", line)

    def test_every_agy_after_a_switch_reports_too(self) -> None:
        s = Scenario(
            self,
            [
                {"status_payload": _payload("a@x.com", 0.01), "events": [quota_event()]},
                {"status_payload": _payload("b@x.com", 0.9), "exit_after": 0.3},
            ],
            [Choice("b@x.com", 90)],
            live=True,
        )
        s.run()
        first, second = s.launches()
        self.assertEqual(_argv(first)[2:], [])
        self.assertEqual(_argv(second)[2:], RESUME)
        self.assertEqual(_settings_of(first), _settings_of(second))
        self.assertEqual([self._cached(s, "a@x.com"), self._cached(s, "b@x.com")], [1, 90])

    def test_a_session_without_live_quota_gets_its_arguments_untouched(self) -> None:
        s = Scenario(self, [{"exit_after": 0.3}])
        s.run(["--model", "m"])
        self.assertEqual(s.launches()[0]["argv"], ["--model", "m"])


if __name__ == "__main__":
    unittest.main()
