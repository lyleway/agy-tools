"""agy-auto --selftest: the checks, the sandbox, the report, and runs against a scripted agy.

The real agy is never started; the end-to-end run against it is `agy-auto --selftest`.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from agylib import hooks, probe, selftest
from agylib.build_record import Build, identify
from agylib.events import StopEvent, parse_event
from agylib.probe import AgyResult
from agylib.selftest import Check, Report
from tests.scenario import quota_event
from tests.support import FAKE_AGY, FIXTURES, kill_quietly, make_token, survivors, write_plan
from tests.tmpdir import TempDirTestCase

REAL = parse_event((FIXTURES / "stop_quota_payload.json").read_text(encoding="utf-8").strip())
CONVERSATION = "2bc9bf0f-8f91-4eaa-8e8c-88801bcb8158"
BUILD = Build(1, 2)
# Launch steps of the scripted agy: a run that makes the model call and reports the quota error;
# one that reports without making the call; one that makes the call and then ends without its
# hook saying a word; one that stops before the call, as agy does without a network; and two that
# never end (with a helper process, as agy has).
REPORTS_QUOTA: dict[str, object] = {
    "reach_cloud": True,
    "events": [quota_event(conversation_id=CONVERSATION)],
    "exit_after": 0.2,
}
REPORTS_WITHOUT_THE_CALL: dict[str, object] = {
    "events": [quota_event(conversation_id=CONVERSATION)],
    "exit_after": 0.2,
}
HOOK_SILENT: dict[str, object] = {"reach_cloud": True, "exit_after": 0.1, "exit_code": 3}
STOPS_EARLY: dict[str, object] = {
    "say": "Eligibility check failed: no route to host",
    "exit_after": 0.1,
    "exit_code": 3,
}
HANGS_EARLY: dict[str, object] = {"helpers": 1}
HANGS_AFTER_THE_CALL: dict[str, object] = {"reach_cloud": True, "helpers": 1}


def genuine() -> StopEvent:
    assert REAL is not None
    return REAL


def argv_of(launch: dict[str, object]) -> list[str]:
    argv = launch["argv"]
    assert isinstance(argv, list)
    return [str(argument) for argument in argv]


def processes_of(launches: list[dict[str, object]]) -> list[int]:
    """Every agy process the scripted agy started, with the helpers they left running."""
    pids: list[int] = []
    for launch in launches:
        pid, helpers = launch["pid"], launch["helper_pids"]
        assert isinstance(pid, int)
        assert isinstance(helpers, list)
        pids += [pid, *(helper for helper in helpers if isinstance(helper, int))]
    return pids


class SandboxTest(TempDirTestCase):
    def test_trusts_only_its_work_dir_installs_the_hook_and_copies_agy_state(self) -> None:
        real = self.tmp / "real"
        (real / "antigravity-cli" / "cache").mkdir(parents=True)
        (real / "antigravity-cli" / "cache" / "onboarding.json").write_text("{}", encoding="utf-8")
        (real / "antigravity-cli" / "jetski_state.pbtxt").write_text("state", encoding="utf-8")
        with mock.patch("agylib.selftest.REAL_GEMINI_DIR", real):
            sandbox = selftest.prepare_sandbox(self.tmp / "sandbox")
        state = sandbox.gemini_dir / "antigravity-cli"
        settings = json.loads((state / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings, {"trustedWorkspaces": [str(sandbox.work_dir.resolve())]})
        self.assertTrue((state / "cache" / "onboarding.json").is_file())
        self.assertEqual((state / "jetski_state.pbtxt").read_text(encoding="utf-8"), "state")
        self.assertFalse((state / "cache" / "nux_state.json").exists())
        installed = json.loads((sandbox.gemini_dir / "config/hooks.json").read_text("utf-8"))
        self.assertEqual(installed, {hooks.HOOK_NAME: hooks.hook_entry()})
        self.assertNotEqual(sandbox.gemini_dir, real)


class QuotaChecksTest(unittest.TestCase):
    def test_a_genuine_quota_event_passes_every_check(self) -> None:
        checks, conversation = selftest._quota_checks([genuine()])
        self.assertTrue(all(check.ok for check in checks), checks)
        self.assertEqual(conversation, CONVERSATION)

    def test_no_event_at_all_fails_and_has_no_conversation(self) -> None:
        checks, conversation = selftest._quota_checks([])
        self.assertEqual([check.ok for check in checks], [False])
        self.assertEqual(conversation, "")

    def test_each_missing_piece_fails_its_own_check(self) -> None:
        cases = {
            "额度耗尽被识别为 QUOTA": dataclasses.replace(genuine(), error="boom"),
            "事件带会话 ID": dataclasses.replace(genuine(), conversation_id=""),
            "事件带模型名": dataclasses.replace(genuine(), model_name=""),
        }
        for name, event in cases.items():
            with self.subTest(name=name):
                failed = [c.name for c in selftest._quota_checks([event])[0] if not c.ok]
                self.assertIn(name, failed)

    def test_reset_time_is_expected_in_the_error_text(self) -> None:
        event = dataclasses.replace(
            genuine(), error="RESOURCE_EXHAUSTED (code 429): Individual quota reached."
        )
        failed = [c.name for c in selftest._quota_checks([event])[0] if not c.ok]
        self.assertEqual(failed, ["错误文本含恢复时间"])

    def test_resuming_must_stay_in_the_same_conversation(self) -> None:
        mine, other = genuine(), dataclasses.replace(genuine(), conversation_id="other")
        self.assertTrue(selftest._resume_check([mine, mine], CONVERSATION).ok)
        self.assertFalse(selftest._resume_check([], CONVERSATION).ok)
        self.assertFalse(selftest._resume_check([mine, other], CONVERSATION).ok)


class ReportTest(unittest.TestCase):
    def test_a_report_passes_only_when_every_check_does(self) -> None:
        self.assertTrue(Report([Check("a", True), Check("b", True)], BUILD).passed)
        self.assertFalse(Report([Check("a", True), Check("b", False)], BUILD).passed)

    def test_the_problems_name_each_failed_check_with_what_it_saw(self) -> None:
        checks = [Check("a", False, "no event"), Check("b", True), Check("c", False)]
        self.assertEqual(Report(checks, BUILD).problems(), "a（no event）；c")

    def test_what_agy_printed_is_kept_on_one_line(self) -> None:
        checks = [Check("a", False, "error: first\n\n  second\r\nthird ")]
        self.assertEqual(Report(checks, BUILD).problems(), "a（error: first second third）")

    def test_a_report_without_problems_has_none_to_name(self) -> None:
        self.assertEqual(Report([Check("a", True)], BUILD).problems(), "")


class CheckBuildTest(TempDirTestCase):
    """`check_build` against the scripted fake agy: its launch record shows how agy was run."""

    def setUp(self) -> None:
        super().setUp()
        real = self.tmp / "real"
        (real / "antigravity-cli").mkdir(parents=True)
        (real / "antigravity-cli" / "antigravity-oauth-token").write_text(
            make_token("a@x.com"), encoding="utf-8"
        )
        hook = self.tmp / "hook"
        hook.write_text("#!/bin/sh\n", encoding="utf-8")
        # Every directory a run makes lands here, so a leftover is plain to see.
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.real = real
        self.record_file = self.tmp / "record.jsonl"
        accounts = mock.Mock()
        accounts.return_value.slot_raw.return_value = "login"
        self.accounts = accounts.return_value
        for patch in (
            mock.patch.object(probe, "AGY_BIN", FAKE_AGY),
            mock.patch.object(probe, "PROBE_BIN_DIR", self.tmp / "bin"),
            mock.patch.object(selftest, "HOOK_BIN", hook),
            mock.patch.object(selftest, "REAL_GEMINI_DIR", real),
            mock.patch.object(selftest, "AccountStore", accounts),
            mock.patch.object(tempfile, "tempdir", str(self.scratch)),
            mock.patch.object(selftest, "_RUN_TIMEOUT_SECONDS", 2),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def check(
        self, launches: list[dict[str, object]], cancel: threading.Event | None = None
    ) -> Report:
        plan = write_plan(self.tmp, launches)
        with mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)}):
            return selftest.check_build(cancel)

    def launches(self) -> list[dict[str, object]]:
        if not self.record_file.exists():
            return []
        lines = self.record_file.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    @staticmethod
    def failed(report: Report) -> list[str]:
        return [check.name for check in report.checks if not check.ok]

    def assert_agy_gone(self) -> None:
        pids = processes_of(self.launches())
        for pid in pids:
            self.addCleanup(kill_quietly, pid)
        self.assertEqual(survivors(pids), [])

    def assert_nothing_left_behind(self) -> None:
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_an_agy_whose_hook_delivers_what_the_supervisor_needs_passes(self) -> None:
        report = self.check([REPORTS_QUOTA, REPORTS_QUOTA])
        self.assertTrue(report.passed, report.problems())
        self.assertEqual(report.build, identify(FAKE_AGY))
        self.assert_nothing_left_behind()

    def test_agy_is_run_twice_in_a_sandbox_against_the_fake_server(self) -> None:
        self.check([REPORTS_QUOTA, REPORTS_QUOTA])
        first, second = self.launches()
        for launch, prompt in ((first, "ping"), (second, "继续")):
            argv = argv_of(launch)
            self.assertEqual(argv[argv.index("-p") + 1], prompt)
            self.assertEqual(argv[argv.index("--print-timeout") + 1], "45s")
            self.assertEqual(argv[0], "--gemini_dir")
            self.assertNotEqual(Path(argv[1]), self.real)
            self.assertEqual(Path(str(launch["cwd"])).name, "work")
            self.assertTrue(str(launch["cloud_url"]).startswith("http://127.0.0.1:"))
        self.assertIn(f"--conversation={CONVERSATION}", argv_of(second))
        self.assertFalse(any(arg.startswith("--conversation") for arg in argv_of(first)))
        self.assertNotEqual(first["events_env"], second["events_env"])

    def test_agy_may_not_replace_itself_while_it_is_being_judged(self) -> None:
        self.check([REPORTS_QUOTA, REPORTS_QUOTA])
        self.assertEqual({launch["auto_update"] for launch in self.launches()}, {"true"})

    def test_an_agy_whose_hook_delivers_nothing_fails_and_shows_its_log(self) -> None:
        report = self.check([HOOK_SILENT])
        self.assertEqual(report.build, identify(FAKE_AGY))
        self.assertFalse(report.passed)
        self.assertEqual(self.failed(report), ["钩子送达 Stop 事件", "agy 运行", "agy 日志末尾"])
        self.assertEqual(len(self.launches()), 1)
        self.assert_nothing_left_behind()

    def test_a_resume_that_stays_silent_fails(self) -> None:
        report = self.check([REPORTS_QUOTA, HOOK_SILENT])
        self.assertEqual(self.failed(report)[:1], ["--conversation=<id> 续接同一会话"])

    def test_an_agy_that_reports_without_the_model_call_is_still_judged(self) -> None:
        # Whatever the hook delivered is judged: a changed protocol must not go unnoticed.
        report = self.check([REPORTS_WITHOUT_THE_CALL, REPORTS_WITHOUT_THE_CALL])
        self.assertTrue(report.passed, report.problems())
        self.assertEqual(report.build, identify(FAKE_AGY))

    def test_an_agy_that_stops_before_the_model_call_judges_nothing(self) -> None:
        # Without a network agy stops at its own start-up checks, which says nothing about hooks.
        report = self.check([STOPS_EARLY])
        self.assertIsNone(report.build)
        self.assertEqual(self.failed(report), ["agy 走到了模型调用"])
        self.assertIn("no route to host", report.problems())
        self.assertEqual(len(self.launches()), 1)
        self.assert_nothing_left_behind()

    def test_a_resume_that_stops_before_the_model_call_judges_nothing(self) -> None:
        report = self.check([REPORTS_QUOTA, STOPS_EARLY])
        self.assertIsNone(report.build)
        self.assertEqual(self.failed(report), ["agy 走到了模型调用"])

    def test_an_agy_that_hangs_before_the_model_call_judges_nothing_and_is_killed_whole(
        self,
    ) -> None:
        with mock.patch.object(selftest, "_RUN_TIMEOUT_SECONDS", 1):
            started = time.monotonic()
            report = self.check([HANGS_EARLY])
        self.assertLess(time.monotonic() - started, 10)
        self.assertIsNone(report.build)
        self.assertIn("运行超时", report.problems())
        self.assert_agy_gone()
        self.assert_nothing_left_behind()

    def test_an_agy_that_hangs_after_the_model_call_fails_and_is_killed_whole(self) -> None:
        with mock.patch.object(selftest, "_RUN_TIMEOUT_SECONDS", 1):
            started = time.monotonic()
            report = self.check([HANGS_AFTER_THE_CALL])
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(report.build, identify(FAKE_AGY))
        self.assertIn("运行超时", report.problems())
        self.assert_agy_gone()
        self.assert_nothing_left_behind()

    def test_cancelling_abandons_the_run_and_judges_nothing(self) -> None:
        cancel = threading.Event()

        def cancel_once_agy_runs() -> None:
            while not self.record_file.exists():
                time.sleep(0.02)
            cancel.set()

        threading.Thread(target=cancel_once_agy_runs, daemon=True).start()
        started = time.monotonic()
        report = self.check([HANGS_EARLY], cancel)
        self.assertLess(time.monotonic() - started, 10)
        self.assertIsNone(report.build)
        self.assertIn("自检被取消", self.failed(report))
        self.assert_agy_gone()
        self.assert_nothing_left_behind()

    def test_an_agy_that_asks_to_sign_in_again_judges_nothing(self) -> None:
        asks_to_sign_in = AgyResult(-1, "", "login refresh failed", "oauth_prompt")
        with mock.patch.object(probe, "run_agy", return_value=asks_to_sign_in):
            report = self.check([])
        self.assertIsNone(report.build)
        self.assertIn("agy 登录有效", self.failed(report))
        self.assert_nothing_left_behind()

    def test_an_agy_replaced_while_being_judged_judges_nothing(self) -> None:
        builds = iter([Build(1, 1), Build(1, 2)])
        with mock.patch.object(selftest, "installed_build", side_effect=lambda: next(builds)):
            report = self.check([REPORTS_QUOTA, REPORTS_QUOTA])
        self.assertIsNone(report.build)
        self.assertIn("agy 在自检期间保持不变", self.failed(report))

    def test_a_sandbox_that_cannot_be_made_judges_nothing(self) -> None:
        with mock.patch.object(selftest, "prepare_sandbox", side_effect=OSError("disk full")):
            report = self.check([])
        self.assertIsNone(report.build)
        self.assertIn("disk full", report.problems())
        self.assertEqual(self.launches(), [])
        self.assert_nothing_left_behind()

    def test_a_missing_precondition_judges_nothing_and_never_starts_agy(self) -> None:
        cases: dict[str, contextlib.AbstractContextManager[object]] = {
            "agy 可执行文件存在": mock.patch.object(probe, "AGY_BIN", self.tmp / "no-agy"),
            "钩子脚本已安装": mock.patch.object(selftest, "HOOK_BIN", self.tmp / "no-hook"),
            "已登录 agy": mock.patch.object(self.accounts, "slot_raw", return_value=None),
        }
        for name, missing in cases.items():
            with self.subTest(missing=name), missing:
                report = self.check([REPORTS_QUOTA, REPORTS_QUOTA])
                self.assertIsNone(report.build)
                self.assertEqual(self.failed(report), [name])
                self.assertEqual(self.launches(), [])


class RunTest(unittest.TestCase):
    def run_selftest(
        self, report: Report, save_error: OSError | None = None
    ) -> tuple[int, str, str, mock.MagicMock]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(selftest, "check_build", return_value=report),
            mock.patch.object(selftest, "BuildRecord") as record_class,
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            record_class.return_value.save.side_effect = save_error
            code = selftest.run()
        return code, out.getvalue(), err.getvalue(), record_class.return_value

    def test_a_pass_is_printed_and_remembered(self) -> None:
        code, out, _, record = self.run_selftest(Report([Check("事件", True)], BUILD))
        self.assertEqual(code, 0)
        self.assertIn("通过  事件", out)
        self.assertIn("自检通过", out)
        record.save.assert_called_once_with(BUILD, "passed")

    def test_a_failure_is_printed_and_remembered_for_that_build(self) -> None:
        code, out, _, record = self.run_selftest(Report([Check("事件", False, "没有收到")], BUILD))
        self.assertEqual(code, 1)
        self.assertIn("失败  事件  [没有收到]", out)
        self.assertIn("自检失败", out)
        record.save.assert_called_once_with(BUILD, "failed")

    def test_nothing_is_remembered_when_no_build_could_be_judged(self) -> None:
        code, out, _, record = self.run_selftest(Report([Check("前置", False, "缺失")]))
        self.assertEqual(code, 1)
        self.assertIn("失败  前置  [缺失]", out)
        self.assertIn("自检没有得出结论", out)
        self.assertNotIn("自检失败", out)
        record.save.assert_not_called()

    def test_a_record_that_cannot_be_kept_is_mentioned_without_changing_the_verdict(self) -> None:
        code, _, err, _ = self.run_selftest(
            Report([Check("事件", True)], BUILD), save_error=OSError("disk full")
        )
        self.assertEqual(code, 0)
        self.assertIn("disk full", err)


if __name__ == "__main__":
    unittest.main()
