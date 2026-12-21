"""`agy-core launch`: a terminal session run in-process against a scratch environment."""

from __future__ import annotations

import dataclasses
import json
import os
import shlex
import sys
import time
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from agylib import build_verifier, cli_sessions, quota
from agylib.build_record import Build, BuildRecord
from agylib.build_verifier import BuildVerifier
from agylib.display_switch import set_enabled
from agylib.quota import AccountQuota, reset_epoch
from agylib.selftest import Check, Report
from agylib.supervisor import Supervisor
from agylib.usage_cache import UsageCache, advance
from tests.core_command import A, B, C, CoreCommandTest
from tests.scenario import quota_event, third_party_event
from tests.support import FIXTURES, TEST_SETTINGS, write_plan

_USAGE = quota.parse_usage((FIXTURES / "usage_real.json").read_text(encoding="utf-8"))
assert _USAGE is not None
KNOWN = AccountQuota("ok", _USAGE.buckets(), _USAGE.members)


class LaunchCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(os.chdir, Path.cwd())
        self.workdir = self.tmp / "project"
        self.workdir.mkdir()
        self.status_file = self.tmp / "status" / "s1.json"

    def run_launch(
        self, *extra: str, account: str = B, steps: list[dict[str, object]] | None = None
    ) -> tuple[int, str, str]:
        plan = write_plan(self.tmp, steps or [{"exit_after": 0.2}])
        argv = ["launch", "--account", account, "--status-file", str(self.status_file), *extra]
        with mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)}):
            return self.run_command(*argv)

    def launch(
        self, *extra: str, account: str = B, steps: list[dict[str, object]] | None = None
    ) -> int:
        return self.run_launch(*extra, account=account, steps=steps)[0]

    def record(self) -> list[dict[str, object]]:
        path = self.tmp / "record.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def status(self) -> dict[str, object]:
        # The status file is UTF-8 (it carries Chinese messages); the platform default is not.
        status: dict[str, object] = json.loads(self.status_file.read_text(encoding="utf-8"))
        return status

    def test_a_pinned_session_runs_in_the_folder_on_that_account_and_model(self) -> None:
        code = self.launch("--cwd", str(self.workdir), "--model", "gemini-3.8-flash-high")
        self.assertEqual(code, 0)
        (launch,) = self.record()
        self.assertEqual(launch["slot"], B)
        self.assertEqual(Path(str(launch["cwd"])).resolve(), self.workdir.resolve())
        argv = launch["argv"]
        assert isinstance(argv, list)
        self.assertEqual(argv[:2], ["--model", "gemini-3.8-flash-high"])
        self.assertEqual(self.status()["mode"], "pinned")
        self.assertEqual(self.status()["account"], B)
        self.assertEqual(self.env.store.current_email(), A)

    def test_an_automatic_session_starts_on_an_account_of_its_group(self) -> None:
        self.set_groups({A: "Free", B: "Pro", C: "Pro"})
        code = self.launch("--cwd", str(self.workdir), account="auto:Pro")
        self.assertEqual(code, 0)
        # A is first in the list but belongs to another group.
        self.assertEqual(self.record()[0]["slot"], B)
        self.assertEqual(self.status()["mode"], "auto")

    def test_an_automatic_session_in_a_group_too_small_to_rotate_never_starts_agy(self) -> None:
        self.set_groups({A: "Free", B: "Pro", C: "Pro"})
        code, _, _ = self.run_launch("--cwd", str(self.workdir), account="auto:Free")
        self.assertEqual(code, 2)
        self.assertEqual(self.status()["state"], "failed")
        self.assertIn("分组「Free」", str(self.status()["message"]))
        self.assertFalse((self.tmp / "record.jsonl").exists())

    def test_resuming_reopens_the_conversation(self) -> None:
        self.launch("--cwd", str(self.workdir), "--resume", "conv-123")
        argv = self.record()[0]["argv"]
        assert isinstance(argv, list)
        self.assertIn("--conversation=conv-123", argv)

    def _settings_of_agy(self, user_settings: dict[str, str] | None = None) -> dict[str, object]:
        """The `--settings` of the agy a session starts, once the session feeds the quota cache."""
        data_dir = self.tmp / "agy-data"
        data_dir.mkdir()
        if user_settings is not None:
            (data_dir / "settings.json").write_text(json.dumps(user_settings), encoding="utf-8")
        self.env = dataclasses.replace(
            self.env,
            cli_data_dir=data_dir,
            live_dir=self.tmp / "live",
            statusline_bin=self.tmp / "statusline",
        )
        self.launch("--cwd", str(self.workdir))
        argv = self.record()[0]["argv"]
        assert isinstance(argv, list)
        self.assertEqual(argv[0], "--settings")
        settings: dict[str, object] = json.loads(str(argv[1]))
        return settings

    @unittest.skipIf(sys.platform == "win32", "Windows has no status line helper")
    def test_a_session_starts_agy_in_full_screen_mode(self) -> None:
        self.assertEqual(self._settings_of_agy()["altScreenMode"], "always")

    @unittest.skipIf(sys.platform == "win32", "Windows has no status line helper")
    def test_a_rendering_mode_the_user_chose_is_kept(self) -> None:
        self.assertNotIn("altScreenMode", self._settings_of_agy({"altScreenMode": "never"}))

    def _status_line_words(self) -> list[str]:
        line = self._settings_of_agy()["statusLine"]
        assert isinstance(line, dict)
        return shlex.split(str(line["command"]))

    @unittest.skipIf(sys.platform == "win32", "Windows has no status line helper")
    def test_a_session_shows_the_hud(self) -> None:
        words = self._status_line_words()
        self.assertIn(str(self.env.hud_bin), shlex.split(words[2]))
        self.assertTrue(self.env.hud_bin.is_file())

    @unittest.skipIf(sys.platform == "win32", "Windows has no status line helper")
    def test_the_hud_of_a_session_leaves_the_quota_to_the_sidebar(self) -> None:
        words = self._status_line_words()
        self.assertEqual(shlex.split(words[2])[-2:], [str(self.env.hud_bin), "quota,reset"])

    @unittest.skipIf(sys.platform == "win32", "Windows has no status line helper")
    def test_a_session_of_a_user_who_switched_the_hud_off_shows_none(self) -> None:
        set_enabled(self.env.hud_file, False)
        self.assertEqual(len(self._status_line_words()), 2)
        self.assertFalse(self.env.hud_bin.exists())

    @unittest.skipIf(sys.platform == "win32", "Windows has no status line helper")
    def test_a_session_of_the_app_sets_no_terminal_title(self) -> None:
        # The app draws the tabs itself, and the terminal inside it has no title to show.
        self.assertNotIn("title", self._settings_of_agy())

    def test_an_unknown_account_never_starts_agy(self) -> None:
        code, out, err = self.run_launch("--cwd", str(self.workdir), account="nobody@x.com")
        self.assertEqual(code, 2)
        self.assertEqual(self.status()["state"], "failed")
        self.assertIn("不在账号列表", str(self.status()["message"]))
        self.assertFalse((self.tmp / "record.jsonl").exists())
        # The terminal stays empty: the banner above it carries the explanation.
        self.assertEqual((out, err), ("", ""))

    def test_a_pinned_session_that_runs_dry_notifies_in_the_apps_name(self) -> None:
        steps: list[dict[str, object]] = [{"events": [quota_event()], "exit_after": 4.0}]
        with (
            # The supervisor's real timings (a 2 s credential grace) outlast this short fake agy.
            mock.patch.object(
                cli_sessions, "Supervisor", partial(Supervisor, settings=TEST_SETTINGS)
            ),
            mock.patch.object(cli_sessions, "desktop_notification") as notify,
        ):
            code, _, err = self.run_launch("--cwd", str(self.workdir), steps=steps)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.status()["state"], "exhausted")
        notify.assert_called_once()
        self.assertEqual(notify.call_args.kwargs["title"], "Agy 管家")

    def test_a_limit_the_session_runs_into_reaches_the_quota_cache_the_app_reads(self) -> None:
        UsageCache({B: advance(None, KNOWN, 1.0)}, self.env.cache_path).save()
        steps: list[dict[str, object]] = [{"events": [third_party_event()], "exit_after": 1.0}]
        started = time.time()
        with (
            mock.patch.object(
                cli_sessions, "Supervisor", partial(Supervisor, settings=TEST_SETTINGS)
            ),
            mock.patch.object(cli_sessions, "desktop_notification"),
        ):
            code, _, err = self.run_launch("--cwd", str(self.workdir), steps=steps)
        self.assertEqual((code, err), (0, ""))
        state, message = self.status()["state"], str(self.status()["message"])
        self.assertEqual(state, "exhausted")
        self.assertIn("Claude / GPT 额度已用尽", message)
        entry = UsageCache.load(self.env.cache_path).get(B)
        assert entry is not None
        window = entry.latest.quota.buckets["c5"]
        ends = reset_epoch(window.reset)
        assert ends is not None
        self.assertEqual(window.pct, 0)
        self.assertAlmostEqual(ends, started + 4 * 3600 + 59 * 60 + 45, delta=30)
        self.assertEqual(entry.latest.quota.buckets["g5"], KNOWN.buckets["g5"])
        self.assertEqual(len(self.record()), 1)

    def test_the_session_runs_inside_the_background_watch_of_the_agy_build(self) -> None:
        events: list[str] = []
        watch = mock.MagicMock()
        watch.return_value.__enter__.side_effect = lambda: events.append("watch begins")
        watch.return_value.__exit__.side_effect = lambda *_: events.append("watch ends")

        def run(_args: list[str]) -> int:
            events.append("agy runs")
            return 0

        supervisor = mock.MagicMock()
        supervisor.return_value.run.side_effect = run
        record_file = self.tmp / "build-record.json"
        notice_file = self.tmp / "update-notice.json"
        self.env = dataclasses.replace(
            self.env, build_record_file=record_file, update_notice_file=notice_file
        )
        with (
            mock.patch.object(cli_sessions, "watch_agy", watch),
            mock.patch.object(cli_sessions, "Supervisor", supervisor),
        ):
            code = self.launch("--cwd", str(self.workdir))
        self.assertEqual((code, events), (0, ["watch begins", "agy runs", "watch ends"]))
        journal, agy_bin, watched_record_file, watched_notice_file = watch.call_args.args
        self.assertIs(journal, supervisor.call_args.kwargs["journal"])
        # The agy the session runs is the one watched for a newer version.
        self.assertEqual(agy_bin, supervisor.call_args.kwargs["agy_bin"])
        self.assertEqual((watched_record_file, watched_notice_file), (record_file, notice_file))

    def test_a_build_that_fails_its_check_notifies_in_the_apps_name(self) -> None:
        build = Build(1, 2)
        failing = Report([Check("钩子送达 Stop 事件", False, "没有收到任何事件")], build)
        record_file = self.tmp / "build-record.json"
        self.env = dataclasses.replace(self.env, build_record_file=record_file)
        verifier = partial(BuildVerifier, installed=lambda: build, checker=lambda _: failing)
        with (
            mock.patch.object(build_verifier, "BuildVerifier", verifier),
            mock.patch.object(build_verifier, "_RETRY_PAUSE_SECONDS", 0.0),
            mock.patch.object(cli_sessions, "desktop_notification") as notify,
        ):
            # The scripted agy outlives the check, which runs beside it on its own thread.
            code, _, err = self.run_launch("--cwd", str(self.workdir), steps=[{"exit_after": 1.0}])
        self.assertEqual((code, err), (0, ""))
        notify.assert_called_once()
        self.assertIn("自动切换", notify.call_args.args[0])
        self.assertEqual(notify.call_args.kwargs["title"], "Agy 管家")
        self.assertEqual(BuildRecord(record_file).result_of(build), "failed")

    def test_a_missing_folder_never_starts_agy(self) -> None:
        code = self.launch("--cwd", str(self.tmp / "gone"))
        self.assertEqual(code, 2)
        self.assertIn("工作目录", str(self.status()["message"]))
        self.assertFalse((self.tmp / "record.jsonl").exists())

    def test_old_launch_logs_are_cleaned_up(self) -> None:
        self.env.launch_log_dir.mkdir()
        old, new = self.env.launch_log_dir / "old.log", self.env.launch_log_dir / "new.log"
        old.write_text("x")
        new.write_text("x")
        os.utime(old, (1, 1))
        self.launch("--cwd", str(self.workdir))
        self.assertEqual((old.exists(), new.exists()), (False, True))


if __name__ == "__main__":
    unittest.main()
