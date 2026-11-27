"""agy-core commands, run in-process against a scratch environment and a fake keychain."""

from __future__ import annotations

import json
import os
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from agylib import cli_sessions, hooks, refresh
from agylib.accounts import AccountError, load_accounts
from agylib.acp_supervisor import AcpSupervisor
from agylib.cloud_probe import CloudProbeResult
from agylib.probe import AgyResult
from agylib.supervisor import Supervisor
from agylib.usage_cache import UsageCache
from tests.core_command import A, B, C, CoreCommandTest
from tests.probe_results import MODELS_OK
from tests.scenario import quota_event
from tests.support import ACCOUNTS, TEST_SETTINGS, write_plan

_USAGE_REAL = (Path(__file__).parent / "fixtures" / "usage_real.json").read_text(encoding="utf-8")
GOOD = refresh.quota_from_result(AgyResult(0, _USAGE_REAL, ""))
GOOD_MODELS = tuple(refresh.models_from_result(MODELS_OK) or ())


class EditCommandTest(CoreCommandTest):
    def test_rotation_toggles_membership(self) -> None:
        self.assertEqual(self.result("rotation", B, "off"), {"ok": True})
        self.assertEqual(self.env.manual_only_file.read_text().split(), [B])
        self.assertEqual(self.result("rotation", B, "on"), {"ok": True})
        self.assertEqual(self.env.manual_only_file.read_text().split(), [])

    def test_rotation_of_an_unknown_account_is_an_error(self) -> None:
        code, out, _ = self.run_command("rotation", "nobody@x.com", "off")
        self.assertEqual(code, 1)
        self.assertIn("不在账号列表", str(self.lines(out)[0]["error"]))

    def test_remove_forgets_the_account_and_its_stored_login(self) -> None:
        self.result("remove", B)
        self.assertEqual(load_accounts(self.env.accounts_file), [A, C])
        self.assertIsNone(self.env.store.backup_raw(B))
        self.assertEqual(self.env.store.current_email(), A)

    def test_a_failed_removal_says_what_to_do_and_journals_the_cause(self) -> None:
        refusal = AccountError("没能清除登录信息，请确认钥匙串已解锁后再试", "keychain said no")
        with mock.patch.object(self.env.store, "delete_backup", side_effect=refusal):
            code, out, _ = self.run_command("remove", B)
        self.assertEqual((code, self.lines(out)), (1, [{"error": str(refusal)}]))
        self.assertIn("keychain said no", self.env.journal_file.read_text(encoding="utf-8"))


class SetupCommandTest(CoreCommandTest):
    def test_health_reports_missing_pieces(self) -> None:
        payload = self.result("health")
        self.assertTrue(payload["agy_installed"])
        self.assertIsNotNone(payload["hook_problem"])
        self.assertNotIn("recovered_login", payload)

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

        def fake_probe(_raw: str, *, need_models: bool = True, **_kw: object) -> CloudProbeResult:
            return CloudProbeResult(
                quota=GOOD,
                models=GOOD_MODELS if need_models else None,
                models_fetched=need_models,
            )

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
        for patch in (
            mock.patch("agylib.probe.QUOTA_GEMINI_DIR", self.tmp / "gemini"),
            mock.patch("agylib.probe.REAL_GEMINI_DIR", self.tmp / "real-gemini"),
            mock.patch("agylib.probe.PROBE_BIN_DIR", self.tmp / "bin"),
        ):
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
        return [json.loads(line) for line in path.read_text().splitlines()]

    def status(self) -> dict[str, object]:
        status: dict[str, object] = json.loads(self.status_file.read_text())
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

    def test_an_automatic_session_starts_on_a_pool_account(self) -> None:
        self.env.manual_only_file.write_text(f"{A}\n")
        code = self.launch("--cwd", str(self.workdir), account="auto")
        self.assertEqual(code, 0)
        self.assertEqual(self.record()[0]["slot"], B)
        self.assertEqual(self.status()["mode"], "auto")

    def test_resuming_reopens_the_conversation(self) -> None:
        self.launch("--cwd", str(self.workdir), "--resume", "conv-123")
        argv = self.record()[0]["argv"]
        assert isinstance(argv, list)
        self.assertIn("--conversation=conv-123", argv)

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


class AcpSessionCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(os.chdir, Path.cwd())
        self.workdir = self.tmp / "project"
        self.workdir.mkdir()

    def run_acp(
        self, *extra: str, account: str = B, steps: list[dict[str, object]] | None = None
    ) -> tuple[int, list[dict[str, object]], str]:
        plan = write_plan(self.tmp, steps or [{}])
        read_end, write_end = os.pipe()
        os.close(write_end)
        self.addCleanup(os.close, read_end)
        argv = ["acp-session", "--account", account, *extra]
        with mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)}):
            code, out, err = self.run_command(*argv, stdin_fd=read_end)
        return code, self.lines(out), err

    def record(self) -> list[dict[str, object]]:
        path = self.tmp / "record.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_pinned_session_starts_in_folder_on_selected_account_and_model(self) -> None:
        with mock.patch.object(
            cli_sessions, "AcpSupervisor", partial(AcpSupervisor, settings=TEST_SETTINGS)
        ):
            code, events, err = self.run_acp(
                "--cwd", str(self.workdir), "--model", "gemini-4-neon-high"
            )
        self.assertEqual((code, err), (0, ""))
        (launch,) = self.record()
        self.assertEqual(launch["slot"], B)
        self.assertEqual(Path(str(launch["cwd"])).resolve(), self.workdir.resolve())
        ready = next(e for e in events if e.get("event") == "ready")
        self.assertEqual(ready["account"], B)
        self.assertEqual(ready["model"], "gemini-4-neon-high")
        self.assertEqual(ready["mode"], "pinned")
        self.assertEqual(self.env.store.current_email(), A)

    def test_automatic_session_starts_on_a_pool_account(self) -> None:
        self.env.manual_only_file.write_text(f"{A}\n")
        with mock.patch.object(
            cli_sessions, "AcpSupervisor", partial(AcpSupervisor, settings=TEST_SETTINGS)
        ):
            code, events, _ = self.run_acp("--cwd", str(self.workdir), account="auto")
        self.assertEqual(code, 0)
        self.assertEqual(self.record()[0]["slot"], B)
        ready = next(e for e in events if e.get("event") == "ready")
        self.assertEqual(ready["mode"], "auto")

    def test_load_flag_replays_history_and_reports_loaded(self) -> None:
        with mock.patch.object(
            cli_sessions, "AcpSupervisor", partial(AcpSupervisor, settings=TEST_SETTINGS)
        ):
            code, events, _ = self.run_acp("--cwd", str(self.workdir), "--load", "conv-123")
        self.assertEqual(code, 0)
        ready = next(e for e in events if e.get("event") == "ready")
        self.assertTrue(ready["loaded"])
        self.assertEqual(ready["session_id"], "conv-123")

    def test_unknown_account_emits_failed_status_without_starting_agy(self) -> None:
        code, events, err = self.run_acp("--cwd", str(self.workdir), account="nobody@x.com")
        self.assertEqual((code, err), (2, ""))
        self.assertEqual(events[0]["state"], "failed")
        self.assertIn("不在账号列表", str(events[0]["message"]))
        self.assertFalse((self.tmp / "record.jsonl").exists())

    def test_missing_folder_emits_failed_status_without_starting_agy(self) -> None:
        code, events, _ = self.run_acp("--cwd", str(self.tmp / "gone"))
        self.assertEqual(code, 2)
        self.assertEqual(events[0]["state"], "failed")
        self.assertIn("工作目录", str(events[0]["message"]))
        self.assertFalse((self.tmp / "record.jsonl").exists())

    def test_old_launch_logs_are_cleaned_up(self) -> None:
        self.env.launch_log_dir.mkdir()
        old, new = self.env.launch_log_dir / "old.log", self.env.launch_log_dir / "new.log"
        old.write_text("x")
        new.write_text("x")
        os.utime(old, (1, 1))
        with mock.patch.object(
            cli_sessions, "AcpSupervisor", partial(AcpSupervisor, settings=TEST_SETTINGS)
        ):
            self.run_acp("--cwd", str(self.workdir))
        self.assertEqual((old.exists(), new.exists()), (False, True))


class RefreshSingleAccountCommandTest(CoreCommandTest):
    def test_refresh_email_targets_single_account_and_rejects_unknown(self) -> None:
        with mock.patch.object(
            refresh,
            "probe_account",
            return_value=CloudProbeResult(quota=GOOD, models=GOOD_MODELS, models_fetched=True),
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
