"""Talking to the Antigravity app's own language server: finding it, and what it reports."""

from __future__ import annotations

import json
import os
import time
import unittest
from unittest import mock

from agylib.app_engine import AppEngine, AppEngineError, AppLink
from tests.fake_language_server import CSRF_TOKEN, FakeLanguageServer, Shown
from tests.support import ACCOUNTS, FakeAntigravityApp, FakeKeychain, sign_in_app
from tests.tmpdir import TempDirTestCase

A, B, _ = ACCOUNTS
NO_SUCH_PROCESS = 999_999_999


class AppEngineTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.keychain = FakeKeychain()
        sign_in_app(self.keychain, A)
        self.app = FakeAntigravityApp(self.keychain, running=True)
        self.daemon = self.tmp / "daemon"
        self.server = FakeLanguageServer(self.keychain, {A: Shown(), B: Shown()})
        self.addCleanup(self.server.close)
        self.engine = AppEngine(self.app, self.daemon)

    def connected(self) -> AppLink:
        link = self.engine.connect()
        assert link is not None
        return link


class FindingTheServerTest(AppEngineTest):
    def test_the_server_of_the_running_app_is_found_by_its_announcement(self) -> None:
        self.server.announce(self.daemon)
        self.assertEqual(self.connected().port, self.server.port)

    def test_no_announcement_means_no_server(self) -> None:
        self.assertIsNone(self.engine.connect())

    def test_an_announcement_of_a_server_that_has_gone_is_not_followed(self) -> None:
        self.server.announce(self.daemon, pid=NO_SUCH_PROCESS)
        self.assertIsNone(self.engine.connect())

    def test_a_process_that_is_not_part_of_the_app_is_not_taken_for_its_server(self) -> None:
        self.server.announce(self.daemon)
        self.app.pids = frozenset({1})
        self.assertIsNone(self.engine.connect())

    def test_a_closed_app_has_no_server_even_if_it_left_an_announcement(self) -> None:
        self.server.announce(self.daemon)
        self.app.is_running = False
        self.assertIsNone(self.engine.connect())

    def test_an_app_whose_processes_cannot_be_listed_is_not_talked_to(self) -> None:
        self.server.announce(self.daemon)
        self.app.listing_error = OSError("ps failed")
        self.assertIsNone(self.engine.connect())

    def test_the_newest_announcement_of_a_live_server_wins(self) -> None:
        older = FakeLanguageServer(self.keychain, {})
        self.addCleanup(older.close)
        old_file = older.announce(self.daemon)
        os.utime(old_file, (time.time() - 100, time.time() - 100))
        self.server.announce(self.daemon)
        self.assertEqual(self.connected().port, self.server.port)

    def test_a_stale_newer_announcement_does_not_hide_the_live_one(self) -> None:
        self.server.announce(self.daemon)
        stale = FakeLanguageServer(self.keychain, {})
        self.addCleanup(stale.close)
        stale.announce(self.daemon, pid=NO_SUCH_PROCESS)
        self.assertEqual(self.connected().port, self.server.port)

    def test_announcements_that_cannot_be_trusted_are_ignored(self) -> None:
        self.daemon.mkdir()
        good = {"pid": os.getpid(), "httpPort": self.server.port, "csrfToken": CSRF_TOKEN}
        broken = [
            "not json",
            json.dumps([1, 2]),
            json.dumps({**good, "pid": True}),
            json.dumps({**good, "pid": 0}),
            json.dumps({**good, "httpPort": 0}),
            json.dumps({**good, "httpPort": 70_000}),
            json.dumps({**good, "httpPort": "80"}),
            json.dumps({**good, "csrfToken": ""}),
            json.dumps({k: v for k, v in good.items() if k != "csrfToken"}),
        ]
        for number, text in enumerate(broken):
            (self.daemon / f"hub_{number}.json").write_text(text, encoding="utf-8")
        self.assertIsNone(self.engine.connect())


class ReadingTheServerTest(AppEngineTest):
    def setUp(self) -> None:
        super().setUp()
        self.server.announce(self.daemon)
        self.link = self.connected()

    def test_the_account_served_comes_with_the_least_quota_left(self) -> None:
        self.server.shown[A] = Shown(models=[0.8, 0.3, 1.0])
        status = self.link.status()
        self.assertEqual((status.email, status.lowest), (A, 0.3))

    def test_a_model_with_only_a_reset_time_has_nothing_left(self) -> None:
        # The server leaves a zero out of its message and names only when the quota returns.
        self.server.shown[A] = Shown(models=[0.9, 0.0])
        self.assertEqual(self.link.status().lowest, 0.0)

    def test_models_the_server_says_nothing_about_are_not_taken_for_empty(self) -> None:
        self.server.shown[A] = Shown(models=[None, 0.6, None])
        self.assertEqual(self.link.status().lowest, 0.6)
        self.server.shown[A] = Shown(models=[None])
        self.assertIsNone(self.link.status().lowest)
        self.server.shown[A] = Shown(models=[])
        self.assertIsNone(self.link.status().lowest)

    def test_the_quota_windows_are_read_as_the_app_shows_them(self) -> None:
        self.server.shown[A] = Shown(windows={"gemini-5h": 0.0, "3p-weekly": 0.42})
        buckets = {bucket.bucket_id: bucket for bucket in self.link.quota()}
        self.assertEqual(buckets["gemini-5h"].remaining, 0.0)
        self.assertEqual(buckets["gemini-5h"].window, "5h")
        self.assertEqual(buckets["3p-weekly"].remaining, 0.42)

    def test_the_server_follows_the_login_only_once_asked_to_read_it_again(self) -> None:
        sign_in_app(self.keychain, B)
        self.assertEqual(self.link.status().email, A)
        self.link.reread_login()
        self.assertEqual(self.link.status().email, B)

    def test_every_request_carries_the_servers_token_and_goes_to_its_service(self) -> None:
        self.link.reread_login()
        self.link.status()
        self.assertEqual(
            self.server.requests, [("HasAuthToken", CSRF_TOKEN), ("GetUserStatus", CSRF_TOKEN)]
        )

    def test_the_token_never_shows_in_a_printout_of_the_link(self) -> None:
        self.assertNotIn(CSRF_TOKEN, repr(self.link))

    def test_a_request_goes_to_the_machine_itself_whatever_proxy_is_set(self) -> None:
        proxy = {"http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}
        with mock.patch.dict(os.environ, proxy):
            self.assertEqual(self.link.status().email, A)

    def test_a_wrong_token_is_refused(self) -> None:
        with self.assertRaises(AppEngineError) as refused:
            AppLink(self.server.port, "wrong").status()
        self.assertIn("403", refused.exception.detail)

    def test_a_server_that_fails_is_reported_in_plain_words_with_the_cause_apart(self) -> None:
        self.server.fails_with = 500
        with self.assertRaises(AppEngineError) as failed:
            self.link.status()
        self.assertEqual(str(failed.exception), "Antigravity 没有按预期回应")
        self.assertIn("GetUserStatus: HTTP 500", failed.exception.detail)

    def test_an_answer_that_is_not_json_is_an_error(self) -> None:
        self.server.answers_garbage = True
        with self.assertRaises(AppEngineError):
            self.link.status()

    def test_a_server_that_is_gone_is_an_error(self) -> None:
        self.server.close()
        with self.assertRaises(AppEngineError):
            self.link.status()

    def test_an_answer_without_an_account_is_an_error(self) -> None:
        self.server.shown.pop(A)
        with self.assertRaises(AppEngineError) as nobody:
            self.link.status()
        self.assertIn("no account", nobody.exception.detail)


if __name__ == "__main__":
    unittest.main()
