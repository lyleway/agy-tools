"""Proactive switching to an account whose weekly window is about to reset."""

from __future__ import annotations

import dataclasses
import time
import unittest
from datetime import datetime, timezone

from agylib.quota import AccountQuota, Bucket
from agylib.selection import Choice
from agylib.supervisor_settings import Settings
from agylib.usage_cache import UsageCache
from tests.scenario import RESUME, Scenario
from tests.support import ACCOUNTS, TEST_SETTINGS, recorded_status

A, B, C = ACCOUNTS


def _settings(
    *, idle: float = 0.15, interval: float = 0.05, cooldown: float = 0.0
) -> Settings:
    return dataclasses.replace(
        TEST_SETTINGS,
        expiring_idle_seconds=idle,
        expiring_check_interval_seconds=interval,
        expiring_cooldown_seconds=cooldown,
    )


def _reset_after(hours: float) -> str:
    moment = datetime.fromtimestamp(time.time() + hours * 3600.0, timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _put(s: Scenario, email: str, *, gw: int, gw_hours: float, g5: int = 100) -> None:
    now = time.time()
    cache = UsageCache.load(s.cache_path)
    cache.record(
        email,
        AccountQuota(
            "ok",
            {
                "gw": Bucket(gw, _reset_after(gw_hours)),
                "g5": Bucket(g5, _reset_after(2.0)),
            },
        ),
        now,
    )
    cache.save()


class ExpiringSwitchTest(unittest.TestCase):
    def test_an_idle_session_moves_to_an_expiring_account_and_continues(self) -> None:
        s = Scenario(
            self,
            [
                {
                    "status_payload": recorded_status("idle", quota={}),
                    "events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}],
                },
                {"exit_after": 0.2},
            ],
            [Choice(B, 60)],
            settings=_settings(),
            live=True,
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=1.0)
        _put(s, C, gw=80, gw_hours=48.0)
        code, err = s.run()
        self.assertEqual(code, 0)
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (A, B))
        argv = second["argv"]
        assert isinstance(argv, list)
        self.assertEqual(argv[2:], RESUME)
        self.assertEqual((s.pick_calls, s.pick_pools), ([(A, "gemini")], [[B]]))
        self.assertEqual(s.slot_email(), B)
        self.assertIn("主动切换", err)
        self.assertIn("并继续", err)
        self.assertIn("主动切换", s.journal())

    def test_an_anchored_session_updates_its_status_to_the_new_account(self) -> None:
        s = Scenario(
            self,
            [
                {"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}]},
                {"exit_after": 0.2},
            ],
            [Choice(B, 60)],
            anchor=A,
            settings=_settings(),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=1.0)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual(len(s.launches()), 2)
        self.assertEqual((s.status()["state"], s.status()["account"]), ("running", B))

    def test_a_pinned_session_is_never_moved(self) -> None:
        s = Scenario(
            self,
            [{"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}], "exit_after": 0.5}],
            [Choice(B, 60)],
            anchor=A,
            pinned=True,
            settings=_settings(),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=1.0)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual((len(s.launches()), s.pick_calls), (1, []))

    def test_a_session_idle_for_too_short_does_not_move(self) -> None:
        s = Scenario(
            self,
            [{"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}], "exit_after": 0.35}],
            [Choice(B, 60)],
            settings=_settings(idle=5.0),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=1.0)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual((len(s.launches()), s.pick_calls), (1, []))

    def test_a_cli_session_without_live_activity_is_not_switched(self) -> None:
        s = Scenario(
            self,
            [{"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}], "exit_after": 0.5}],
            [Choice(B, 60)],
            settings=_settings(),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=1.0)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual((len(s.launches()), s.pick_calls), (1, []))

    def test_a_working_session_is_not_interrupted(self) -> None:
        working = recorded_status("working", quota={})
        s = Scenario(
            self,
            [
                {
                    "status_payload": working,
                    "events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}],
                    "exit_after": 0.5,
                }
            ],
            [Choice(B, 60)],
            settings=_settings(),
            live=True,
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=1.0)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual((len(s.launches()), s.pick_calls), (1, []))

    def test_a_switch_cooldown_prevents_an_immediate_second_move(self) -> None:
        s = Scenario(
            self,
            [
                {"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}]},
                {"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}], "exit_after": 0.5},
            ],
            [Choice(B, 60), Choice(C, 60)],
            anchor=A,
            settings=_settings(cooldown=10.0),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=2.0)
        _put(s, C, gw=50, gw_hours=1.0)
        code, _ = s.run()
        self.assertEqual(code, 0)
        self.assertEqual((len(s.launches()), len(s.pick_calls)), (2, 1))
