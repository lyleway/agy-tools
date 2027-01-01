"""agyq wiring: when it refreshes, what it prints, and how it ends."""

from __future__ import annotations

import contextlib
import io
import json
import os
import time
import unittest
from unittest import mock

from agylib import cli_quota
from agylib.accounts import AccountError, AccountStore, MemoryTokenSlot
from agylib.backoff import RETRY_AFTER_SECONDS
from agylib.catalog import Model, ModelCatalog
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota, Bucket
from agylib.refresh import Progress
from agylib.usage_cache import UsageCache, advance
from tests.support import FIXTURES, FakeKeychain, make_token
from tests.tmpdir import TempDirTestCase

ACCOUNTS = ["a@x.com", "b@x.com", "c@x.com"]
GOOD = AccountQuota("ok", {"gw": Bucket(60), "g5": Bucket(70), "cw": Bucket(80), "c5": Bucket(90)})
TIMEOUT = AccountQuota("timeout")


class MainTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.now = time.time()
        self.warmup_path = self.tmp / "warmup.json"
        keychain = FakeKeychain()
        keychain.seed(ACCOUNTS)
        self.slot = MemoryTokenSlot(make_token("a@x.com"))
        store = AccountStore(keychain, slot=self.slot)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.dict(os.environ))
        os.environ.pop("COLORTERM", None)
        for name, value in (
            ("AccountStore", mock.Mock(return_value=store)),
            ("load_accounts", mock.Mock(return_value=list(ACCOUNTS))),
            ("terminal", mock.Mock()),
            ("atexit", mock.Mock()),
        ):
            stack.enter_context(mock.patch.object(cli_quota, name, value))
        self.refresh = stack.enter_context(mock.patch.object(cli_quota, "refresh_stale"))
        self.load = stack.enter_context(mock.patch.object(UsageCache, "load"))
        self.catalog_load = stack.enter_context(
            mock.patch.object(ModelCatalog, "load", return_value=ModelCatalog())
        )
        stack.enter_context(mock.patch.object(cli_quota, "WARMUP_FILE", self.warmup_path))

    def _cache(self, quota: AccountQuota, age: float) -> UsageCache:
        return UsageCache({email: advance(None, quota, self.now - age) for email in ACCOUNTS})

    def _run(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_quota.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_fresh_cache_is_shown_without_refreshing(self) -> None:
        self.load.return_value = self._cache(GOOD, age=30)
        code, out, _ = self._run()
        self.assertEqual(code, 0)
        self.refresh.assert_not_called()
        for email in ACCOUNTS:
            self.assertIn(email.split("@")[0], out)
        self.assertIn("数据缓存于 0 分钟前", out)

    def test_a_fresh_cache_with_an_unwarmed_family_is_refreshed(self) -> None:
        unused = AccountQuota("ok", {"gw": Bucket(80), "cw": Bucket(100)})
        catalog = ModelCatalog()
        for email in ACCOUNTS:
            catalog.record(email, [Model("claude-sonnet-5-5-high", "Claude Sonnet 5.5")], self.now)
        self.catalog_load.return_value = catalog
        self.load.return_value = self._cache(unused, age=30)
        self.refresh.return_value = self._cache(GOOD, age=0)

        code, _, _ = self._run()
        self.assertEqual(code, 0)
        self.refresh.assert_called_once()
        self.assertFalse(self.refresh.call_args.kwargs["force"])
        self.assertEqual(self.refresh.call_args.kwargs["warmup_path"], self.warmup_path)

        self.warmup_path.write_text(
            json.dumps(
                {
                    "accounts": {
                        email: {"claude": {"attempt_at": self.now}} for email in ACCOUNTS
                    }
                }
            ),
            encoding="utf-8",
        )
        self.refresh.reset_mock()
        self._run()
        self.refresh.assert_not_called()

    def test_stale_cache_is_refreshed_and_the_result_shown(self) -> None:
        self.load.return_value = self._cache(GOOD, age=3600)
        refreshed = self._cache(AccountQuota("ok", {"gw": Bucket(33)}), age=0)
        self.refresh.return_value = refreshed
        code, out, _ = self._run()
        self.assertEqual(code, 0)
        self.refresh.assert_called_once()
        args, kwargs = self.refresh.call_args
        self.assertEqual(args[1], ACCOUNTS)
        self.assertFalse(kwargs["force"])
        self.assertEqual(kwargs["warmup_path"], self.warmup_path)
        self.assertAlmostEqual(kwargs["requested_at"], self.now, delta=5)
        self.assertIn(" 33%", out)

    def test_an_account_missing_from_the_cache_triggers_a_refresh(self) -> None:
        partial = UsageCache({"a@x.com": advance(None, GOOD, self.now)})
        self.load.return_value = partial
        self.refresh.return_value = self._cache(GOOD, age=0)
        self._run()
        self.refresh.assert_called_once()

    def test_force_flag_refreshes_fresh_data_too(self) -> None:
        fresh = self._cache(GOOD, age=5)
        self.load.return_value = fresh
        self.refresh.return_value = fresh
        for flag in ("-f", "--refresh"):
            self.refresh.reset_mock()
            self._run(flag)
            self.assertTrue(self.refresh.call_args.kwargs["force"], flag)

    def test_failures_are_retried_by_the_next_run_after_a_minute(self) -> None:
        self.load.return_value = self._cache(TIMEOUT, age=RETRY_AFTER_SECONDS - 5)
        _, out, _ = self._run()
        self.refresh.assert_not_called()
        self.assertIn("查询超时，稍后自动重试", out)

        self.load.return_value = self._cache(TIMEOUT, age=RETRY_AFTER_SECONDS + 5)
        self.refresh.return_value = self._cache(GOOD, age=0)
        self._run()
        self.refresh.assert_called_once()

    def test_progress_and_waiting_are_reported_on_stderr(self) -> None:
        self.load.return_value = self._cache(GOOD, age=3600)
        self.refresh.return_value = self._cache(GOOD, age=0)
        _, _, quiet = self._run()
        kwargs = self.refresh.call_args.kwargs
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            kwargs["on_wait"]()
            kwargs["on_progress"](Progress(2, 3, "b@x.com", False))
            kwargs["on_progress"](Progress(1, 1, "b@x.com", True))
        shown = err.getvalue()
        self.assertIn("正在等待另一个 agy 工具", shown)
        self.assertIn("[2/3]", shown)
        self.assertIn("正在查询", shown)
        self.assertIn("[重试 1/1]", shown)
        self.assertIn("正在重新查询", shown)
        self.assertNotIn("正在", quiet)  # the final clear leaves no stale progress text

    def test_refresh_errors_exit_with_status_1_and_a_message(self) -> None:
        self.load.return_value = self._cache(GOOD, age=3600)
        self.refresh.side_effect = AccountError(
            "另一个操作正在使用账号，请稍后再试", "lock timeout"
        )
        code, out, err = self._run()
        self.assertEqual((code, out), (1, ""))
        # A terminal user gets the cause as well as the plain words.
        self.assertIn("请稍后再试（lock timeout）", err)

    def test_ctrl_c_ends_quietly_with_status_130(self) -> None:
        self.load.return_value = self._cache(GOOD, age=3600)
        self.refresh.side_effect = KeyboardInterrupt()
        code, out, err = self._run()
        self.assertEqual((code, out), (130, ""))
        self.assertIn("已取消", err)

    def test_single_account_view_explains_a_failed_login_refresh(self) -> None:
        result = AgyResult(-1, "", "登录刷新失败：网络异常或登录已失效", "oauth_prompt")
        with mock.patch.object(cli_quota, "usage_of", return_value=result):
            code, out, _ = self._run("-c")
        self.assertEqual(code, 0)
        self.assertIn("登录刷新失败", out)
        self.load.assert_not_called()

    def test_single_account_view_asks_in_the_home_of_the_login_the_cli_holds(self) -> None:
        with mock.patch.object(cli_quota, "usage_of", return_value=AgyResult(0, "{}", "")) as ask:
            self._run("-c")
        home, login = ask.call_args.args
        self.assertEqual(home.path, ProbeHome("a@x.com").path)
        self.assertEqual(login, self.slot.read())

    def test_single_account_view_says_so_when_the_cli_is_signed_out(self) -> None:
        with (
            mock.patch.object(cli_quota, "usage_of") as ask,
            mock.patch.object(MemoryTokenSlot, "read", return_value=None),
        ):
            code, out, _ = self._run("-c")
        self.assertEqual(code, 0)
        self.assertIn("还没有登录 agy", out)
        ask.assert_not_called()

    def test_single_account_view_shows_the_limits_agy_reports(self) -> None:
        report = (FIXTURES / "usage_real.json").read_text(encoding="utf-8")
        with mock.patch.object(cli_quota, "usage_of", return_value=AgyResult(0, report, "")):
            code, out, _ = self._run("-c")
        self.assertEqual(code, 0)
        self.assertIn("Gemini Models", out)
        self.assertIn("每周 (Weekly)", out)

    def test_single_account_view_shows_why_a_failed_query_failed_not_agys_json(self) -> None:
        stdout = '{"status":"ERROR","error":"/usage failed: boom"}'
        failed = AgyResult(1, stdout, "error: /usage failed: boom\n")
        with mock.patch.object(cli_quota, "usage_of", return_value=failed):
            _, out, _ = self._run("-c")
        self.assertIn("/usage failed: boom", out)
        self.assertNotIn('"status"', out)


if __name__ == "__main__":
    unittest.main()
