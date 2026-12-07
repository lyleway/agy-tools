"""agy-core commands, run in-process against a scratch environment and a fake keychain."""

from __future__ import annotations

import dataclasses
import json
import os
import sys
import unittest
from collections.abc import Callable
from functools import partial
from pathlib import Path
from unittest import mock

from agylib import account_probe, build_verifier, cli_sessions, hooks, refresh
from agylib.account_probe import ProbeResult
from agylib.accounts import AccountError, load_accounts
from agylib.build_record import Build, BuildRecord
from agylib.build_verifier import BuildVerifier
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota
from agylib.selftest import Check, Report
from agylib.supervisor import Supervisor
from agylib.usage_cache import UsageCache
from tests.core_command import A, B, C, CoreCommandTest
from tests.probe_results import MODELS_OK
from tests.scenario import quota_event
from tests.support import ACCOUNTS, FAKE_AGY, TEST_SETTINGS, write_plan

_USAGE_REAL = (Path(__file__).parent / "fixtures" / "usage_real.json").read_text(encoding="utf-8")
GOOD = account_probe.quota_from_result(AgyResult(0, _USAGE_REAL, ""))
GOOD_MODELS = tuple(account_probe.models_from_result(MODELS_OK) or ())


class EditCommandTest(CoreCommandTest):
    def stored_groups(self) -> dict[str, str]:
        groups: dict[str, str] = json.loads(self.env.rotation_groups_file.read_text("utf-8"))
        return groups

    def test_group_puts_an_account_in_a_group_and_takes_it_out_again(self) -> None:
        self.set_groups({})
        self.assertEqual(self.result("group", B, "--name=Pro"), {"group": "Pro"})
        self.assertEqual(self.stored_groups(), {B: "Pro"})
        self.assertEqual(self.result("group", B, "--name="), {"group": None})
        self.assertEqual(self.stored_groups(), {})

    def test_a_group_name_may_start_with_a_dash(self) -> None:
        self.assertEqual(self.result("group", B, "--name=-x"), {"group": "-x"})

    def test_a_group_name_spelled_like_an_existing_one_joins_it(self) -> None:
        self.set_groups({A: "Pro"})
        self.assertEqual(self.result("group", B, "--name=  pro "), {"group": "Pro"})
        self.assertEqual(self.stored_groups(), {A: "Pro", B: "Pro"})

    def test_a_group_name_that_cannot_be_used_is_explained_and_saves_nothing(self) -> None:
        self.set_groups({A: "Pro"})
        code, out, _ = self.run_command("group", B, f"--name={'长' * 25}")
        self.assertEqual(code, 1)
        self.assertIn("分组名", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored_groups(), {A: "Pro"})

    def test_grouping_an_unknown_account_is_an_error(self) -> None:
        code, out, _ = self.run_command("group", "nobody@x.com", "--name=Pro")
        self.assertEqual(code, 1)
        self.assertIn("不在账号列表", str(self.lines(out)[0]["error"]))

    def test_remove_forgets_the_account_and_its_stored_login(self) -> None:
        self.result("remove", B)
        self.assertEqual(load_accounts(self.env.accounts_file), [A, C])
        self.assertIsNone(self.env.store.backup_raw(B))
        self.assertEqual(self.env.store.current_email(), A)

    def test_remove_takes_the_account_out_of_its_group(self) -> None:
        self.set_groups({A: "Pro", B: "Pro"})
        self.result("remove", B)
        self.assertEqual(self.stored_groups(), {A: "Pro"})

    def test_remove_deletes_the_login_copy_kept_for_quota_checks(self) -> None:
        home = ProbeHome(B, self.env.probe_homes)
        home.prepare(self.env.store.backup_raw(B) or "")
        self.assertTrue(home.path.exists())
        self.result("remove", B)
        self.assertFalse(home.path.exists())

    def test_a_failed_removal_says_what_to_do_and_journals_the_cause(self) -> None:
        refusal, code, out = self._remove_while_the_keychain_refuses(B)
        self.assertEqual((code, self.lines(out)), (1, [{"error": str(refusal)}]))
        self.assertIn("keychain said no", self.env.journal_file.read_text(encoding="utf-8"))

    def test_a_failed_removal_changes_nothing(self) -> None:
        self.set_groups({B: "Pro"})
        self._remove_while_the_keychain_refuses(B)
        self.assertEqual(load_accounts(self.env.accounts_file), [A, B, C])
        self.assertEqual(self.stored_groups(), {B: "Pro"})
        self.assertIsNotNone(self.env.store.backup_raw(B))

    def test_removal_finishes_what_a_halfway_attempt_left(self) -> None:
        self.env.store.delete_backup(B)
        self.result("remove", B)
        self.assertEqual(load_accounts(self.env.accounts_file), [A, C])

    def _remove_while_the_keychain_refuses(self, email: str) -> tuple[AccountError, int, str]:
        refusal = AccountError("没能清除登录信息，请确认钥匙串已解锁后再试", "keychain said no")
        with mock.patch.object(self.env.store, "delete_backup", side_effect=refusal):
            code, out, _ = self.run_command("remove", email)
        return refusal, code, out


class SetupCommandTest(CoreCommandTest):
    def test_health_reports_missing_pieces(self) -> None:
        payload = self.result("health")
        self.assertTrue(payload["agy_installed"])
        self.assertIsNotNone(payload["hook_problem"])
        self.assertNotIn("recovered_login", payload)

    def test_health_names_the_agy_it_found(self) -> None:
        payload = self.result("health")
        self.assertTrue(payload["agy_installed"])
        self.assertEqual(payload["agy_path"], str(FAKE_AGY))

    def test_health_names_where_it_looked_when_agy_is_missing(self) -> None:
        missing = self.tmp / "bin" / "agy"
        self.env = dataclasses.replace(self.env, agy_bin=missing)
        payload = self.result("health")
        self.assertFalse(payload["agy_installed"])
        self.assertEqual(payload["agy_path"], str(missing))

    def test_installing_the_hook_clears_the_problem(self) -> None:
        self.env.hook_bin.write_text("#!/bin/sh\n")
        self.env.hook_bin.chmod(0o755)
        self.assertEqual(self.result("install-hook"), {"changed": True})
        self.assertEqual(self.result("install-hook"), {"changed": False})
        self.assertIsNone(self.result("health")["hook_problem"])
        self.assertIn(hooks.HOOK_NAME, self.env.hooks_file.read_text(encoding="utf-8"))

    def test_a_settings_file_that_cannot_be_edited_is_explained_in_plain_words(self) -> None:
        self.env.hooks_file.write_text("{not json", encoding="utf-8")
        code, out, _ = self.run_command("install-hook")
        (reply,) = self.lines(out)
        self.assertEqual(code, 1)
        self.assertNotIn(str(self.env.hooks_file), str(reply["error"]))
        self.assertIn(str(self.env.hooks_file), self.env.journal_file.read_text(encoding="utf-8"))

    def test_conversations_lists_empty_when_cli_data_dir_is_absent(self) -> None:
        self.assertEqual(self.result("conversations"), {"conversations": []})


class RefreshCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()

        def fake_probe(
            _home: ProbeHome,
            _raw: str,
            *,
            models_due: Callable[[AccountQuota], bool],
            **_kw: object,
        ) -> ProbeResult:
            fetch = models_due(GOOD)
            return ProbeResult(GOOD, GOOD_MODELS if fetch else None, models_fetched=fetch)

        patcher = mock.patch.object(refresh, "probe_account", side_effect=fake_probe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_model_lists_arrive_with_the_quota_and_are_shown_per_account(self) -> None:
        self.assertEqual(self.run_command("refresh")[0], 0)
        listed = self.result("accounts")["accounts"]
        assert isinstance(listed, list)
        lists = [item["available_models"] for item in listed]
        self.assertEqual(lists, [lists[0]] * len(ACCOUNTS))
        self.assertIn("claude-sonnet-4-6", [model["id"] for model in lists[0]])
        self.assertEqual(len(lists[0]), 6)

    def test_reports_progress_for_each_stale_account_then_done(self) -> None:
        code, out, _ = self.run_command("refresh", "--force")
        self.assertEqual(code, 0)
        events = self.lines(out)
        self.assertEqual([e["event"] for e in events], ["progress"] * 3 + ["done"])
        self.assertEqual({e["email"] for e in events[:3]}, set(ACCOUNTS))
        self.assertEqual(events[0]["total"], 3)
        self.assertEqual(UsageCache.load(self.env.cache_path).get(B) is not None, True)


class AddAccountCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()
        for patch in (mock.patch("agylib.probe.PROBE_BIN_DIR", self.tmp / "bin"),):
            patch.start()
            self.addCleanup(patch.stop)
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, read_end)
        self.addCleanup(os.close, write_end)
        self.stdin_fd = read_end

    def add(self, step: dict[str, object]) -> tuple[int, list[dict[str, object]]]:
        plan = write_plan(self.tmp, [step])
        with mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)}):
            code, out, _ = self.run_command("add-account", stdin_fd=self.stdin_fd)
        return code, self.lines(out)

    def test_a_new_account_is_reported_and_listed(self) -> None:
        code, events = self.add({"login_email": "new@x.com", "login_auto_after": 0.2})
        self.assertEqual(code, 0)
        self.assertEqual(
            events[-1],
            {"event": "added", "email": "new@x.com", "is_new": True, "auth_method": "consumer"},
        )
        self.assertEqual(events[0]["event"], "url")
        self.assertEqual(load_accounts(self.env.accounts_file), [*ACCOUNTS, "new@x.com"])

    def test_closing_the_app_side_cancels(self) -> None:
        read_end, write_end = os.pipe()
        os.close(write_end)
        self.addCleanup(os.close, read_end)
        plan = write_plan(self.tmp, [{"login_email": "new@x.com", "login_code": "X"}])
        with mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)}):
            code, out, _ = self.run_command("add-account", stdin_fd=read_end)
        self.assertEqual((code, self.lines(out)[-1]), (130, {"event": "cancelled"}))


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


class RefreshSingleAccountCommandTest(CoreCommandTest):
    def test_refresh_email_targets_single_account_and_rejects_unknown(self) -> None:
        with mock.patch.object(
            refresh,
            "probe_account",
            return_value=ProbeResult(GOOD, GOOD_MODELS, models_fetched=True),
        ):
            code, out, _ = self.run_command("refresh", "--force", "--email", B)
        self.assertEqual(code, 0)
        events = self.lines(out)
        progress = [e for e in events if e.get("event") == "progress"]
        self.assertTrue(progress)
        self.assertTrue(
            all(e == {"event": "progress", "position": 1, "total": 1, "email": B} for e in progress)
        )
        self.assertEqual(events[-1], {"event": "done"})

        bad_code, bad_out, _ = self.run_command("refresh", "--force", "--email", "nobody@x.com")
        self.assertEqual(bad_code, 1)
        self.assertEqual(self.lines(bad_out), [{"error": "账号 nobody@x.com 不在账号列表中"}])


if __name__ == "__main__":
    unittest.main()
