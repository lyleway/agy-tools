"""probe_account and usage_of: one account asked inside its own home, under its lock."""

from __future__ import annotations

import threading
import unittest
from pathlib import Path
from unittest import mock

from agylib import account_probe, probe, probe_home
from agylib.account_probe import probe_account, usage_of
from agylib.catalog import Model
from agylib.errors import AccountError
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota, Bucket
from tests.probe_results import GOOD, LOGIN_PROMPT, MODELS_OK, TIMED_OUT
from tests.support import make_token
from tests.tmpdir import TempDirTestCase

EMAIL = "a@x.com"


class AccountProbeTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.home = ProbeHome(EMAIL, self.tmp / "homes")
        self.usage = mock.Mock(side_effect=lambda *_args: GOOD)
        self.models = mock.Mock(side_effect=lambda *_args: MODELS_OK)
        for patcher in (
            mock.patch.object(probe_home, "INSTALLATION_ID_FILE", self.tmp / "missing"),
            mock.patch.object(probe, "query_usage", self.usage),
            mock.patch.object(probe, "query_models", self.models),
            mock.patch.object(account_probe, "LOGIN_RETRY_DELAY_SECONDS", 0),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.login = make_token(EMAIL)

    def _token_file(self) -> Path:
        return self.home.path / "antigravity-cli" / "antigravity-oauth-token"

    def test_usage_is_asked_inside_the_prepared_home(self) -> None:
        result = usage_of(self.home, self.login)
        self.assertEqual(result, GOOD)
        self.usage.assert_called_once_with(self.home.path, None)
        self.assertTrue(self._token_file().is_file())

    def test_a_login_prompt_is_retried_once_and_a_second_one_is_believed(self) -> None:
        self.usage.side_effect = [LOGIN_PROMPT, GOOD]
        self.assertEqual(usage_of(self.home, self.login), GOOD)
        self.assertEqual(self.usage.call_count, 2)

        self.usage.reset_mock()
        self.usage.side_effect = [LOGIN_PROMPT, LOGIN_PROMPT, GOOD]
        self.assertEqual(usage_of(self.home, self.login), LOGIN_PROMPT)
        self.assertEqual(self.usage.call_count, 2)

    def test_other_failures_are_not_retried_inside_the_probe(self) -> None:
        self.usage.side_effect = [TIMED_OUT, GOOD]
        self.assertEqual(usage_of(self.home, self.login), TIMED_OUT)
        self.assertEqual(self.usage.call_count, 1)

    def test_the_model_list_is_fetched_when_due_after_the_quota_is_known(self) -> None:
        seen: list[AccountQuota] = []

        def due(quota: AccountQuota) -> bool:
            seen.append(quota)
            return True

        result = probe_account(self.home, self.login, models_due=due)
        assert result is not None
        self.assertEqual([q.status for q in seen], ["ok"])
        self.assertIn("gemini", seen[0].members)
        self.assertEqual(result.quota.status, "ok")
        self.assertTrue(result.models_fetched)
        self.assertEqual(len(result.models or ()), 6)
        self.models.assert_called_once_with(self.home.path, None)

    def test_no_model_list_is_fetched_when_not_due(self) -> None:
        result = probe_account(self.home, self.login, models_due=lambda _quota: False)
        assert result is not None
        self.assertEqual((result.models, result.models_fetched), (None, False))
        self.models.assert_not_called()

    def test_a_failed_model_list_is_reported_as_fetched_without_models(self) -> None:
        self.models.side_effect = [AgyResult(1, "", "boom")]
        result = probe_account(self.home, self.login, models_due=lambda _quota: True)
        assert result is not None
        self.assertEqual(
            (result.quota.status, result.models, result.models_fetched), ("ok", None, True)
        )

    def test_a_quota_that_is_not_ok_never_asks_for_models(self) -> None:
        self.usage.side_effect = [TIMED_OUT]
        due = mock.Mock(return_value=True)
        result = probe_account(self.home, self.login, models_due=due)
        assert result is not None
        self.assertEqual(result.quota.status, "timeout")
        due.assert_not_called()
        self.models.assert_not_called()

    def test_an_answer_saved_while_waiting_for_the_home_ends_the_probe(self) -> None:
        result = probe_account(
            self.home, self.login, models_due=lambda _quota: True, still_due=lambda: False
        )
        self.assertIsNone(result)
        self.usage.assert_not_called()
        self.assertFalse(self._token_file().exists())

    def test_the_cancel_flag_reaches_every_query(self) -> None:
        cancel = threading.Event()
        probe_account(self.home, self.login, models_due=lambda _quota: True, cancel=cancel)
        self.usage.assert_called_once_with(self.home.path, cancel)
        self.models.assert_called_once_with(self.home.path, cancel)

    def test_warm_runs_after_the_quota_and_list_and_replaces_the_reported_quota(self) -> None:
        warmed = AccountQuota("ok", {"gw": Bucket(90)})
        seen: list[tuple[ProbeHome, AccountQuota, tuple[Model, ...] | None]] = []

        def warm(
            home: ProbeHome, quota: AccountQuota, models: tuple[Model, ...] | None
        ) -> AccountQuota:
            self.models.assert_called_once()
            seen.append((home, quota, models))
            return warmed

        result = probe_account(
            self.home, self.login, models_due=lambda _quota: True, warm=warm
        )
        assert result is not None
        self.assertEqual(result.quota, warmed)
        self.assertEqual(len(result.models or ()), 6)
        self.assertTrue(result.models_fetched)
        expected = account_probe.quota_from_result(GOOD)
        self.assertEqual(seen, [(self.home, expected, result.models)])

    def test_warm_receives_no_models_when_the_list_is_not_fetched(self) -> None:
        seen: list[tuple[Model, ...] | None] = []

        def warm(
            _home: ProbeHome, quota: AccountQuota, models: tuple[Model, ...] | None
        ) -> AccountQuota:
            seen.append(models)
            return quota

        probe_account(self.home, self.login, models_due=lambda _quota: False, warm=warm)
        self.assertEqual(seen, [None])
        self.models.assert_not_called()

    def test_a_quota_that_is_not_ok_never_runs_warm(self) -> None:
        self.usage.side_effect = [TIMED_OUT]
        warm = mock.Mock()
        result = probe_account(
            self.home, self.login, models_due=lambda _quota: True, warm=warm
        )
        assert result is not None
        self.assertEqual(result.quota.status, "timeout")
        warm.assert_not_called()

    def test_warm_runs_while_the_home_is_held(self) -> None:
        def warm(
            _home: ProbeHome, quota: AccountQuota, _models: tuple[Model, ...] | None
        ) -> AccountQuota:
            with (
                mock.patch.object(probe_home, "LOCK_TIMEOUT_SECONDS", 0.2),
                self.assertRaises(AccountError),
                ProbeHome(EMAIL, self.tmp / "homes").exclusive(),
            ):
                self.fail("the home was free while warmup ran")
            return quota

        probe_account(self.home, self.login, models_due=lambda _quota: True, warm=warm)

    def test_queries_run_while_the_home_is_held(self) -> None:
        def ask_while_running(*_args: object) -> AgyResult:
            with (
                mock.patch.object(probe_home, "LOCK_TIMEOUT_SECONDS", 0.2),
                self.assertRaises(AccountError),
                ProbeHome(EMAIL, self.tmp / "homes").exclusive(),
            ):
                self.fail("the home was free while agy ran")
            return GOOD

        self.usage.side_effect = ask_while_running
        usage_of(self.home, self.login)


if __name__ == "__main__":
    unittest.main()
