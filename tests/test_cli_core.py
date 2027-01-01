"""agy-core commands, run in-process against a scratch environment and a fake keychain."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import os
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from agylib import account_probe, cli_core, hooks, refresh
from agylib.account_probe import ProbeResult
from agylib.accounts import AccountError, load_accounts
from agylib.agy_release import Version
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota
from agylib.usage_cache import UsageCache
from tests.core_command import A, B, C, CoreCommandTest
from tests.probe_results import MODELS_OK
from tests.support import ACCOUNTS, FAKE_AGY, write_plan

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

    def test_remove_forgets_the_accounts_warmup_attempts(self) -> None:
        self.env.warmup_file.write_text(
            json.dumps(
                {
                    "accounts": {
                        A: {"gemini": {"attempt_at": 1.0}},
                        B: {"claude": {"attempt_at": 2.0}},
                    }
                }
            ),
            encoding="utf-8",
        )
        self.result("remove", B)
        self.assertEqual(
            json.loads(self.env.warmup_file.read_text(encoding="utf-8")),
            {"accounts": {A: {"gemini": {"attempt_at": 1.0}}}},
        )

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
    def test_the_help_says_what_the_command_is_for_and_not_what_its_code_imports(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            cli_core.main(["--help"])
        text = " ".join(out.getvalue().split())
        self.assertIn("the command line the desktop app drives everything through", text)
        self.assertNotIn("[INPUT]", text)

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

    def test_conversation_model_reads_the_latest_model_from_its_transcript(self) -> None:
        cli = self.tmp / "cli-data"
        logs = cli / "brain" / "conv-1" / ".system_generated" / "logs"
        logs.mkdir(parents=True)
        (logs / "transcript.jsonl").write_text(
            '{"type":"PLANNER_RESPONSE","model":"gemini-4-neon-high"}\n'
            '{"type":"PLANNER_RESPONSE","model":"claude-sonnet-5-5-high"}\n',
            encoding="utf-8",
        )
        self.env = dataclasses.replace(self.env, cli_data_dir=cli)
        self.assertEqual(
            self.result("conversation-model", "conv-1"), {"model": "claude-sonnet-5-5-high"}
        )
        self.assertEqual(self.result("conversation-model", "missing"), {"model": ""})

    def test_delete_conversation_removes_the_database_and_transcript(self) -> None:
        cli = self.tmp / "cli-data"
        db = cli / "conversations" / "conv-1.db"
        db.parent.mkdir(parents=True)
        db.write_bytes(b"db")
        brain = cli / "brain" / "conv-1"
        brain.mkdir(parents=True)
        (brain / "transcript.jsonl").write_text("{}\n", encoding="utf-8")
        self.env = dataclasses.replace(self.env, cli_data_dir=cli)
        self.assertEqual(self.result("delete-conversation", "conv-1"), {"deleted": True})
        self.assertFalse(db.exists())
        self.assertFalse(brain.exists())

    def test_delete_conversation_refuses_an_invalid_id(self) -> None:
        self.env = dataclasses.replace(self.env, cli_data_dir=self.tmp / "cli-data")
        code, out, _ = self.run_command("delete-conversation", "../x")
        self.assertEqual(code, 1)
        self.assertIn("会话编号无效", str(self.lines(out)[0]["error"]))


class AgyVersionCommandTest(CoreCommandTest):
    def version_of(
        self,
        installed: Version | None,
        latest: Version | None,
        *,
        auto_update: bool = True,
    ) -> dict[str, object]:
        with (
            mock.patch.object(
                cli_core, "installed_version", return_value=installed
            ) as installed_version,
            mock.patch.object(cli_core, "latest_version", return_value=latest) as latest_version,
            mock.patch.object(cli_core, "auto_update_enabled", return_value=auto_update),
        ):
            payload = self.result("agy-version")
        installed_version.assert_called_once_with(self.env.agy_bin)
        latest_version.assert_called_once_with()
        return payload

    def test_an_outdated_agy_reports_the_update_and_who_does_it(self) -> None:
        self.assertEqual(
            self.version_of(Version(1, 5, 25), Version(1, 5, 26), auto_update=False),
            {
                "agy_installed": True,
                "installed_version": "1.5.25",
                "latest_version": "1.5.26",
                "auto_update_enabled": False,
                "update_available": True,
            },
        )

    def test_the_newest_agy_is_not_an_update(self) -> None:
        payload = self.version_of(Version(1, 5, 26), Version(1, 5, 26))
        self.assertEqual(payload["update_available"], False)
        self.assertEqual(payload["auto_update_enabled"], True)

    def test_versions_compare_by_number_not_by_text(self) -> None:
        payload = self.version_of(Version(1, 5, 100), Version(1, 5, 26))
        self.assertEqual(payload["update_available"], False)

    def test_an_unknown_newest_version_is_reported_as_unknown(self) -> None:
        payload = self.version_of(Version(1, 5, 25), None)
        self.assertIsNone(payload["latest_version"])
        self.assertIsNone(payload["update_available"])

    def test_an_unknown_installed_version_is_reported_as_unknown(self) -> None:
        payload = self.version_of(None, Version(1, 5, 26))
        self.assertTrue(payload["agy_installed"])
        self.assertIsNone(payload["installed_version"])
        self.assertIsNone(payload["update_available"])

    def test_a_failing_installed_lookup_is_unknown_and_keeps_the_newest(self) -> None:
        with (
            mock.patch.object(cli_core, "installed_version", side_effect=RuntimeError("boom")),
            mock.patch.object(cli_core, "latest_version", return_value=Version(1, 5, 26)),
            mock.patch.object(cli_core, "auto_update_enabled", return_value=True),
        ):
            payload = self.result("agy-version")
        self.assertIsNone(payload["installed_version"])
        self.assertEqual(payload["latest_version"], "1.5.26")
        self.assertIsNone(payload["update_available"])

    def test_a_failing_latest_lookup_is_unknown_and_keeps_the_installed(self) -> None:
        with (
            mock.patch.object(cli_core, "installed_version", return_value=Version(1, 5, 25)),
            mock.patch.object(cli_core, "latest_version", side_effect=RuntimeError("boom")),
            mock.patch.object(cli_core, "auto_update_enabled", return_value=True),
        ):
            payload = self.result("agy-version")
        self.assertEqual(payload["installed_version"], "1.5.25")
        self.assertIsNone(payload["latest_version"])
        self.assertIsNone(payload["update_available"])

    def test_a_missing_agy_is_reported_without_asking_it_or_the_network(self) -> None:
        self.env = dataclasses.replace(self.env, agy_bin=self.tmp / "bin" / "agy")
        with (
            mock.patch.object(cli_core, "installed_version") as installed,
            mock.patch.object(cli_core, "latest_version") as latest,
            mock.patch.object(cli_core, "auto_update_enabled", return_value=False),
        ):
            payload = self.result("agy-version")
        installed.assert_not_called()
        latest.assert_not_called()
        self.assertEqual(
            payload,
            {
                "agy_installed": False,
                "installed_version": None,
                "latest_version": None,
                "auto_update_enabled": False,
                "update_available": None,
            },
        )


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

    def test_a_warmup_start_is_reported_before_progress(self) -> None:
        def fake_refresh(*_args: object, **kwargs: object) -> UsageCache:
            on_warmup = kwargs.get("on_warmup")
            assert callable(on_warmup)
            on_warmup(B)
            return UsageCache()

        with mock.patch.object(cli_core, "refresh_stale", side_effect=fake_refresh):
            code, out, _ = self.run_command("refresh")
        self.assertEqual(code, 0)
        self.assertEqual(self.lines(out), [{"event": "warmup", "email": B}, {"event": "done"}])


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
