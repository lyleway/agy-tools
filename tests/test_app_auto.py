"""Moving the Antigravity app to another account of its group once its account has run out."""

from __future__ import annotations

import threading
import unittest
from collections.abc import Sequence

from agylib.accounts import AccountStore
from agylib.app_auto import AppAutoSwitch, AutoEvent, AutoSources
from agylib.app_engine import AppEngine
from agylib.app_login import AppLogin
from agylib.app_switch import AppSwitch
from agylib.errors import UserFacingError
from agylib.journal import Journal
from agylib.selection import Choice, Family, Shortfall, UnjudgedAccountsError
from tests.fake_language_server import FakeLanguageServer, Shown
from tests.support import (
    ACCOUNTS,
    FakeAntigravityApp,
    FakeKeychain,
    app_login_of,
    make_token,
    sign_in_app,
)
from tests.tmpdir import TempDirTestCase

A, B, C = ACCOUNTS
REST = 300.0
USED_UP = Shown(models=[0.0, 0.9], windows={"gemini-5h": 0.0, "3p-weekly": 0.8})
FINE = Shown(models=[0.9, 0.7], windows={"gemini-5h": 0.9, "3p-weekly": 0.8})


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


class AppAutoTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.keychain = FakeKeychain()
        self.backups = {email: make_token(email, access="backup") for email in ACCOUNTS}
        self.app_login = sign_in_app(self.keychain, A)
        self.app = FakeAntigravityApp(self.keychain, running=True)
        self.server = FakeLanguageServer(self.keychain, {A: USED_UP, B: FINE, C: FINE})
        self.addCleanup(self.server.close)
        self.server.announce(self.tmp / "daemon")
        self.clock = Clock()
        self.notices: list[str] = []
        self.journal_file = self.tmp / "journal.log"
        # What the user chose, who is in the groups, and what `pick` answers.
        self.group: str | None = "G"
        self.members: dict[str, tuple[str, ...]] = {"G": (A, B, C)}
        self.covering = True
        self.choice: Choice | Shortfall | UserFacingError = Choice(B, 90)
        self.picked: list[tuple[tuple[str, ...], str, Family | None]] = []
        engine = AppEngine(self.app, self.tmp / "daemon")
        self.auto = AppAutoSwitch(
            engine=engine,
            switch=AppSwitch(
                AppLogin(self.keychain, self.backups.get), self.app, engine, follow_seconds=0.6
            ),
            sources=AutoSources(
                group=lambda: self.group,
                members=lambda group: self.members.get(group, ()),
                covers=lambda candidate, current: self.covering,
            ),
            store=AccountStore(self.keychain, self.tmp / "slot.lock"),
            pick=self.pick,
            journal=Journal(self.journal_file, self.notices.append),
            clock=self.clock,
        )

    def pick(
        self,
        _store: AccountStore,
        accounts: Sequence[str],
        current: str,
        family: Family | None,
        _cancel: threading.Event,
    ) -> Choice | Shortfall:
        self.picked.append((tuple(accounts), current, family))
        if isinstance(self.choice, UserFacingError):
            raise self.choice
        return self.choice

    def check(self) -> AutoEvent | None:
        return self.auto.check(threading.Event())

    def event(self) -> AutoEvent:
        event = self.check()
        assert event is not None, "the check should have had something to tell"
        return event

    def asked(self) -> list[str]:
        return [method for method, _ in self.server.requests]

    def journal(self) -> str:
        return self.journal_file.read_text(encoding="utf-8")


class WhenNothingIsToBeDoneTest(AppAutoTest):
    def test_without_a_chosen_group_the_app_is_not_even_looked_at(self) -> None:
        self.group = None
        self.assertIsNone(self.check())
        self.assertEqual(self.server.requests, [])

    def test_a_group_of_one_has_nothing_to_move_to(self) -> None:
        self.members = {"G": (A,)}
        self.assertIsNone(self.check())
        self.assertEqual(self.server.requests, [])

    def test_a_group_that_no_longer_exists_does_nothing(self) -> None:
        self.members = {}
        self.assertIsNone(self.check())
        self.assertEqual(self.server.requests, [])

    def test_a_closed_app_is_left_alone(self) -> None:
        self.app.is_running = False
        self.assertIsNone(self.check())
        self.assertEqual(self.server.requests, [])

    def test_an_account_outside_the_group_is_left_alone(self) -> None:
        self.members = {"G": (B, C)}
        self.assertIsNone(self.check())
        self.assertEqual(self.picked, [])

    def test_an_account_with_quota_left_is_left_alone(self) -> None:
        self.server.shown[A] = FINE
        self.assertIsNone(self.check())
        self.assertEqual(self.picked, [])
        self.assertEqual(self.asked(), ["GetUserStatus"])

    def test_a_models_hint_must_be_borne_out_by_the_quota_windows(self) -> None:
        self.server.shown[A] = Shown(models=[0.0], windows={"gemini-5h": 0.9, "3p-weekly": 0.8})
        self.assertIsNone(self.check())
        self.assertEqual(self.picked, [])

    def test_a_window_that_is_almost_empty_counts_as_used_up(self) -> None:
        self.server.shown[A] = Shown(models=[0.04], windows={"gemini-5h": 0.04})
        self.assertEqual(self.event().kind, "switched")

    def test_a_window_with_a_little_left_does_not(self) -> None:
        self.server.shown[A] = Shown(models=[0.06], windows={"gemini-5h": 0.06})
        self.assertIsNone(self.check())

    def test_an_answer_that_cannot_be_read_is_no_verdict(self) -> None:
        self.server.fails_with = 500
        self.assertIsNone(self.check())
        self.assertEqual(self.picked, [])
        self.assertEqual(self.notices, [])


class WhenTheAccountHasRunOutTest(AppAutoTest):
    def test_the_app_is_moved_in_place_to_the_account_picked_for_every_model(self) -> None:
        event = self.event()
        self.assertEqual((event.kind, event.email), ("switched", B))
        self.assertIn(B, event.message)
        self.assertEqual(self.picked, [((B, C), A, None)])
        self.assertEqual(self.server.serving, B)
        self.assertEqual(app_login_of(self.keychain), self.backups[B])
        self.assertEqual(self.app.calls, [])
        self.assertEqual(self.notices, [event.message])
        self.assertIn(f"from {A}", self.journal())

    def test_the_event_is_what_the_manager_receives_as_a_line(self) -> None:
        event = self.event()
        self.assertEqual(
            event.to_json(), {"event": "switched", "message": event.message, "email": B}
        )

    def test_candidates_that_would_not_serve_the_same_models_are_not_asked_about(self) -> None:
        self.covering = False
        self.assertEqual(self.event().kind, "stuck")
        self.assertEqual(self.picked, [])

    def test_after_an_attempt_the_app_is_left_alone_for_a_while(self) -> None:
        self.assertEqual(self.event().kind, "switched")
        self.server.shown[B] = USED_UP
        self.clock.now += REST - 1
        self.assertIsNone(self.check())
        self.assertEqual(len(self.picked), 1)
        self.clock.now += 2
        self.choice = Choice(C, 80)
        event = self.event()
        self.assertEqual((event.kind, event.email), ("switched", C))
        self.assertEqual(self.server.serving, C)

    def test_an_app_that_has_just_been_moved_is_left_alone_while_its_new_account_has_quota(
        self,
    ) -> None:
        self.assertEqual(self.event().kind, "switched")
        self.assertIsNone(self.check())
        self.assertEqual(len(self.picked), 1)


class WhenNobodyCanTakeOverTest(AppAutoTest):
    def test_nobody_with_enough_left_is_told_once_and_the_app_stays_where_it_is(self) -> None:
        self.choice = Shortfall("b@x.com: 5h 0%")
        event = self.event()
        self.assertEqual(event.kind, "stuck")
        self.assertIn("「G」", event.message)
        self.assertEqual(self.notices, [event.message])
        self.assertIn("b@x.com: 5h 0%", self.journal())
        self.assertEqual(app_login_of(self.keychain), self.app_login)
        self.assertEqual(self.server.requests[-1][0], "RetrieveUserQuotaSummary")

    def test_the_same_trouble_is_not_told_again_at_every_attempt(self) -> None:
        self.choice = Shortfall("b@x.com: 5h 0%")
        self.event()
        self.clock.now += REST + 1
        self.assertIsNone(self.check())
        self.assertEqual(len(self.picked), 2)
        self.assertEqual(len(self.notices), 1)
        self.assertEqual(self.journal().count("b@x.com: 5h 0%"), 2)

    def test_the_trouble_is_told_again_once_the_account_was_well_in_between(self) -> None:
        self.choice = Shortfall("b@x.com: 5h 0%")
        self.event()
        self.server.shown[A] = FINE
        self.assertIsNone(self.check())
        self.server.shown[A] = USED_UP
        self.clock.now += REST + 1
        self.event()
        self.assertEqual(len(self.notices), 2)

    def test_a_candidate_with_a_small_remainder_is_still_used(self) -> None:
        self.choice = Choice(B, 10)
        event = self.event()
        self.assertEqual((event.kind, event.email), ("switched", B))
        self.assertEqual(app_login_of(self.keychain), self.backups[B])

    def test_candidates_that_could_not_be_judged_are_reported_in_their_own_words(self) -> None:
        self.choice = UnjudgedAccountsError("没能确认其余账号的额度，请检查网络", "b: failed")
        event = self.event()
        self.assertEqual(event.message, "没能确认其余账号的额度，请检查网络")
        self.assertIn("b: failed", self.journal())

    def test_an_account_without_a_saved_login_is_reported_not_switched_to(self) -> None:
        del self.backups[B]
        event = self.event()
        self.assertEqual(event.kind, "stuck")
        self.assertIn(B, event.message)
        self.assertEqual(app_login_of(self.keychain), self.app_login)


class WhenTheAppCannotBeMovedInPlaceTest(AppAutoTest):
    def test_the_app_is_never_quit_and_the_user_is_asked_to_switch_by_hand(self) -> None:
        self.server.follows_login = False
        event = self.event()
        self.assertEqual(event.kind, "stuck")
        self.assertIn("自己换号", event.message)
        self.assertEqual(self.app.calls, [])
        self.assertTrue(self.app.is_running)
        self.assertEqual(app_login_of(self.keychain), self.app_login)
        self.assertEqual(self.server.serving, A)


if __name__ == "__main__":
    unittest.main()
