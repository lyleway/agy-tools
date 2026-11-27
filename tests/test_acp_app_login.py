"""What a desktop (ACP) session does to the app's login: only automatic switches carry over."""

from __future__ import annotations

import threading

from agylib.catalog import Model, ModelCatalog
from agylib.selection import Choice
from tests.acp_harness import A, AcpSessionTestCase, B, C, SendFn, WaitDoneFn
from tests.support import app_login_of, make_token

QUOTA = "RESOURCE_EXHAUSTED (code 429): Individual quota reached."
NOT_SYNCED = "没有同步 app 登录："


class AcpAppLoginTest(AcpSessionTestCase):
    def journal_text(self) -> str:
        path = self.tmp / "journal.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def quota_turn(self) -> dict[str, object]:
        return {
            "acp_turns": [
                {
                    "chunks": [f"\n⚠ {QUOTA}"],
                    "events": [{"error": QUOTA, "model_name": "gemini-3.8-flash-high"}],
                }
            ]
        }

    def hand_off_automatically(
        self, app_account: str, pool: list[str] | None = None
    ) -> list[dict[str, object]]:
        """A session on A runs out of quota and is resumed on B; returns what it emitted."""

        def drive(
            send: SendFn,
            _events: list[dict[str, object]],
            wait_done: WaitDoneFn,
            _cond: threading.Condition,
        ) -> None:
            send({"cmd": "prompt", "turn_id": "t1", "text": "build feature"})
            wait_done(2)

        resumed: dict[str, object] = {"acp_turns": [{"chunks": ["Continued seamlessly!"]}]}
        code, events = self.run_session(
            [self.quota_turn(), resumed],
            initial_account=A,
            pool=pool,
            pick_fn=lambda *_args: Choice(B, 90),
            app_account=app_account,
            drive=drive,
        )
        self.assertEqual(code, 0)
        self.assertEqual([e["account"] for e in events if e.get("event") == "ready"], [A, B])
        return events

    def test_the_app_follows_an_automatic_handoff_to_the_account_it_resumed_on(self) -> None:
        self.hand_off_automatically(app_account=A)
        self.assertEqual(app_login_of(self.keychain), make_token(B, access="backup"))
        self.assertIn(f"已把 app 登录从 {A} 换到 {B}", self.journal_text())

    def test_an_app_signed_in_to_an_account_outside_the_rotation_is_left_alone(self) -> None:
        self.hand_off_automatically(app_account=C, pool=[A, B])
        self.assertEqual(app_login_of(self.keychain), make_token(C, access="app"))
        self.assertIn(f"{NOT_SYNCED}app 登录的是 {C}", self.journal_text())

    def test_a_pinned_session_never_touches_the_app(self) -> None:
        def drive(
            send: SendFn,
            _events: list[dict[str, object]],
            wait_done: WaitDoneFn,
            _cond: threading.Condition,
        ) -> None:
            send({"cmd": "prompt", "turn_id": "t1", "text": "hi"})
            wait_done(1)

        code, events = self.run_session(
            [self.quota_turn()],
            initial_account=B,
            pinned=True,
            app_account=B,
            drive=drive,
        )
        self.assertEqual(code, 0)
        self.assertTrue(any(e.get("state") == "exhausted" for e in events))
        self.assertEqual(app_login_of(self.keychain), make_token(B, access="app"))
        self.assertNotIn("app 登录", self.journal_text())

    def test_a_manual_switch_never_touches_the_app(self) -> None:
        catalog = ModelCatalog()
        for email in (A, C):
            catalog.record(email, [Model("gemini-3.8-flash-high", "Flash")], 0.0)

        def drive(
            send: SendFn,
            events: list[dict[str, object]],
            _wait_done: WaitDoneFn,
            cond: threading.Condition,
        ) -> None:
            send({"cmd": "switch_account", "account": C})
            with cond:
                while sum(1 for e in events if e.get("event") == "ready") < 2:
                    self.assertTrue(cond.wait(15.0))

        code, events = self.run_session(
            [{}, {}], initial_account=A, catalog=catalog, app_account=A, drive=drive
        )
        self.assertEqual(code, 0)
        self.assertEqual([e["account"] for e in events if e.get("event") == "ready"], [A, C])
        self.assertEqual(app_login_of(self.keychain), make_token(A, access="app"))
        self.assertNotIn("app 登录", self.journal_text())
