"""Proactive switching to an account whose weekly window is about to reset."""

from __future__ import annotations

import dataclasses
import time
import unittest
from datetime import datetime, timezone

from agylib.catalog import Model, ModelCatalog
from agylib.quota import AccountQuota, Bucket
from agylib.selection import Choice
from agylib.supervisor_settings import Settings
from agylib.usage_cache import UsageCache
from tests.scenario import RESUME, Scenario
from tests.support import ACCOUNTS, TEST_SETTINGS, recorded_status

FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")
SONNET = Model("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)")
OPUS = Model("claude-opus-5-5-high", "Claude Opus 5.5 (High)")

A, B, C = ACCOUNTS


def _settings(*, idle: float = 0.15, interval: float = 0.05, cooldown: float = 0.0) -> Settings:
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


def _put_buckets(s: Scenario, email: str, buckets: dict[str, Bucket]) -> None:
    cache = UsageCache.load(s.cache_path)
    cache.record(email, AccountQuota("ok", buckets), time.time())
    cache.save()


def _catalog_of(**lists: list[Model]) -> ModelCatalog:
    catalog = ModelCatalog()
    for name, models in lists.items():
        catalog.record(f"{name}@x.com", models, 0.0)
    return catalog


def _idle_steps() -> list[dict[str, object]]:
    return [
        {"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}]},
        {"exit_after": 0.2},
    ]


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


class DualFamilyExpiringSwitchTest(unittest.TestCase):
    def test_an_idle_gemini_session_drains_an_expiring_claude_window_cross_family(self) -> None:
        catalog = _catalog_of(a=[FLASH], b=[SONNET])
        s = Scenario(
            self,
            _idle_steps(),
            [Choice(B, 60)],
            anchor=A,
            catalog=lambda: catalog,
            settings=_settings(),
        )
        _put_buckets(
            s,
            A,
            {
                "gw": Bucket(80, _reset_after(24.0)),
                "g5": Bucket(100, _reset_after(2.0)),
                "cw": Bucket(100, ""),
                "c5": Bucket(100, ""),
            },
        )
        _put_buckets(
            s,
            B,
            {"cw": Bucket(60, _reset_after(1.0)), "c5": Bucket(100, _reset_after(2.0))},
        )
        code, err = s.run()
        self.assertEqual(code, 0)
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (A, B))
        self.assertEqual(second["argv"], ["--model", SONNET.id, *RESUME])
        self.assertEqual(s.pick_calls, [(A, "claude")])
        self.assertEqual(s.pick_pools, [[B]])
        status = s.status()
        self.assertEqual(
            (status["state"], status["account"], status["model"]), ("running", B, SONNET.id)
        )
        self.assertEqual(s.supervisor._tracker.model_id, SONNET.id)
        for text in ("主动切换", "改用 Claude Sonnet 5.5 (High)", "并继续"):
            self.assertIn(text, err)
            self.assertIn(text, s.journal())

    def test_an_idle_claude_session_drains_an_expiring_gemini_window(self) -> None:
        catalog = _catalog_of(a=[SONNET], b=[FLASH])
        steps: list[dict[str, object]] = [
            {"events": [{"after": 0.05, "reason": "NO_TOOL_CALL", "model_name": SONNET.id}]},
            {"exit_after": 0.2},
        ]
        s = Scenario(
            self,
            steps,
            [Choice(B, 65)],
            anchor=A,
            catalog=lambda: catalog,
            settings=_settings(),
        )
        _put_buckets(
            s,
            A,
            {
                "gw": Bucket(100, ""),
                "g5": Bucket(100, ""),
                "cw": Bucket(80, _reset_after(24.0)),
                "c5": Bucket(100, _reset_after(2.0)),
            },
        )
        _put_buckets(
            s,
            B,
            {"gw": Bucket(65, _reset_after(1.0)), "g5": Bucket(100, _reset_after(2.0))},
        )
        s.run()
        self.assertEqual(s.pick_calls, [(A, "gemini")])
        self.assertEqual(s.pick_pools, [[B]])
        self.assertEqual(s.launches()[1]["argv"], ["--model", FLASH.id, *RESUME])
        self.assertEqual(s.supervisor._tracker.model_id, FLASH.id)

    def test_the_cross_family_expiring_target_uses_a_listed_fallback_model(self) -> None:
        catalog = _catalog_of(a=[FLASH], b=[OPUS])
        s = Scenario(
            self,
            _idle_steps(),
            [Choice(B, 60)],
            anchor=A,
            catalog=lambda: catalog,
            settings=_settings(),
        )
        _put_buckets(
            s,
            A,
            {
                "gw": Bucket(80, _reset_after(24.0)),
                "g5": Bucket(100, _reset_after(2.0)),
                "cw": Bucket(100, ""),
                "c5": Bucket(100, ""),
            },
        )
        _put_buckets(
            s,
            B,
            {"cw": Bucket(60, _reset_after(1.0)), "c5": Bucket(100, _reset_after(2.0))},
        )
        s.run()
        self.assertEqual(s.launches()[1]["argv"], ["--model", OPUS.id, *RESUME])
        self.assertIn("改用 Claude Opus 5.5 (High)", s.journal())

    def test_the_earlier_reset_of_either_family_is_drained_first(self) -> None:
        catalog = _catalog_of(a=[FLASH, SONNET], b=[FLASH], c=[SONNET])
        s = Scenario(
            self,
            _idle_steps(),
            [Choice(C, 55)],
            anchor=A,
            catalog=lambda: catalog,
            settings=_settings(),
        )
        _put_buckets(
            s,
            A,
            {
                "gw": Bucket(80, _reset_after(24.0)),
                "g5": Bucket(100, _reset_after(2.0)),
                "cw": Bucket(100, ""),
                "c5": Bucket(100, ""),
            },
        )
        _put_buckets(
            s,
            B,
            {"gw": Bucket(50, _reset_after(5.0)), "g5": Bucket(100, _reset_after(2.0))},
        )
        _put_buckets(
            s,
            C,
            {"cw": Bucket(55, _reset_after(1.0)), "c5": Bucket(100, _reset_after(2.0))},
        )
        s.run()
        self.assertEqual(s.pick_calls, [(A, "claude")])
        self.assertEqual(s.pick_pools, [[C]])
        self.assertEqual(s.launches()[1]["slot"], C)

    def test_a_freshly_confirmed_tail_below_twenty_percent_is_swept_same_family(self) -> None:
        s = Scenario(
            self,
            _idle_steps(),
            [Choice(B, 12)],
            anchor=A,
            settings=_settings(),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=12, gw_hours=1.0)
        s.run()
        self.assertEqual(s.pick_calls, [(A, "gemini")])
        self.assertEqual(s.pick_pools, [[B]])
        self.assertEqual(s.launches()[1]["slot"], B)

    def test_a_tiny_tail_is_still_swept_before_it_resets(self) -> None:
        s = Scenario(
            self,
            [{"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}], "exit_after": 0.4}],
            [Choice(B, 4)],
            anchor=A,
            settings=_settings(),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=4, gw_hours=1.0)
        s.run()
        self.assertEqual(s.pick_calls, [(A, "gemini")])
        self.assertEqual(s.pick_pools, [[B]])
        self.assertEqual(s.launches()[1]["slot"], B)

    def test_a_low_other_family_tail_is_chased_cross_family(self) -> None:
        catalog = _catalog_of(a=[FLASH], b=[SONNET])
        s = Scenario(
            self,
            [{"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}], "exit_after": 0.4}],
            [Choice(B, 10)],
            anchor=A,
            catalog=lambda: catalog,
            settings=_settings(),
        )
        _put_buckets(
            s,
            A,
            {
                "gw": Bucket(80, _reset_after(24.0)),
                "g5": Bucket(100, _reset_after(2.0)),
                "cw": Bucket(100, ""),
                "c5": Bucket(100, ""),
            },
        )
        _put_buckets(
            s,
            B,
            {"cw": Bucket(10, _reset_after(1.0)), "c5": Bucket(100, _reset_after(2.0))},
        )
        s.run()
        self.assertEqual(s.pick_calls, [(A, "claude")])
        self.assertEqual(s.pick_pools, [[B]])
        self.assertEqual(s.launches()[1]["slot"], B)

    def test_an_expired_or_unused_current_weekly_window_is_safe_to_leave(self) -> None:
        for current_bucket in (
            Bucket(80, _reset_after(-1.0)),
            Bucket(100, ""),
        ):
            with self.subTest(current_bucket):
                s = Scenario(
                    self,
                    _idle_steps(),
                    [Choice(B, 60)],
                    anchor=A,
                    settings=_settings(),
                )
                _put_buckets(
                    s,
                    A,
                    {"gw": current_bucket, "g5": Bucket(100, _reset_after(2.0))},
                )
                _put(s, B, gw=50, gw_hours=2.0)
                s.run()
                self.assertEqual(s.launches()[1]["slot"], B)

    def test_a_proactive_move_does_not_spend_the_fast_fail_breaker(self) -> None:
        from tests.scenario import quota_event

        s = Scenario(
            self,
            [
                {"events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}]},
                {"events": [quota_event(after=0.05)]},
                {"events": [quota_event(after=0.05)]},
                {"exit_after": 0.2},
            ],
            [Choice(B, 60), Choice(C, 80), Choice(A, 80)],
            anchor=A,
            settings=_settings(),
        )
        _put(s, A, gw=80, gw_hours=24.0)
        _put(s, B, gw=50, gw_hours=1.0)
        code, err = s.run()
        self.assertEqual((code, len(s.launches()), len(s.pick_calls)), (0, 4, 3))
        self.assertEqual([launch["slot"] for launch in s.launches()], [A, B, C, A])
        self.assertNotIn("立即再次耗尽", err)

    def test_an_unknown_current_weekly_reset_keeps_the_session(self) -> None:
        for current_bucket in (
            Bucket(80, ""),
            Bucket(80, "not a time"),
        ):
            with self.subTest(current_bucket):
                s = Scenario(
                    self,
                    [
                        {
                            "events": [{"after": 0.05, "reason": "NO_TOOL_CALL"}],
                            "exit_after": 0.4,
                        }
                    ],
                    [Choice(B, 60)],
                    anchor=A,
                    settings=_settings(),
                )
                _put_buckets(
                    s,
                    A,
                    {"gw": current_bucket, "g5": Bucket(100, _reset_after(2.0))},
                )
                _put(s, B, gw=50, gw_hours=2.0)
                s.run()
                self.assertEqual((len(s.launches()), s.pick_calls), (1, []))
