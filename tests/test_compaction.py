"""The auto-compaction threshold: saved choice, core command, and the env agy starts with."""

from __future__ import annotations

import dataclasses
import os
import subprocess
import unittest
from unittest import mock

from agylib import _platform, cli_auto, compaction
from agylib.agy_process import AgyProcess
from agylib.compaction import (
    OVERRIDE_ENV,
    RECOMMENDED_LIMIT,
    load_mode,
    save_mode,
    with_compaction_env,
)
from agylib.errors import UserFacingError
from agylib.supervisor_settings import Settings
from tests.core_command import CoreCommandTest
from tests.support import FAKE_AGY
from tests.tmpdir import TempDirTestCase


class CompactionSettingTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "compaction.json"

    def test_recommended_until_switched_to_agy_default(self) -> None:
        self.assertEqual(load_mode(self.path), "recommended")
        save_mode(self.path, "default")
        self.assertEqual(load_mode(self.path), "default")
        save_mode(self.path, "recommended")
        self.assertEqual(load_mode(self.path), "recommended")

    def test_damaged_or_unknown_setting_falls_back_to_recommended(self) -> None:
        self.path.write_text("not json", encoding="utf-8")
        self.assertEqual(load_mode(self.path), "recommended")
        self.path.write_text('{"mode": "custom"}', encoding="utf-8")
        self.assertEqual(load_mode(self.path), "recommended")

    def test_an_unsaveable_choice_is_reported(self) -> None:
        blocked = self.tmp / "file"
        blocked.write_text("", encoding="utf-8")
        with self.assertRaises(UserFacingError) as caught:
            save_mode(blocked / "compaction.json", "default")
        self.assertIn("没能保存", str(caught.exception))
        self.assertEqual(load_mode(self.path), "recommended")


class CompactionCommandTest(CoreCommandTest):
    def test_the_recommendation_is_the_default_and_can_be_switched_back_and_forth(self) -> None:
        self.assertEqual(self.result("compaction"), {"mode": "recommended"})
        self.assertEqual(self.result("compaction", "default"), {"mode": "default"})
        self.assertEqual(self.result("compaction"), {"mode": "default"})
        self.assertEqual(self.result("compaction", "recommended"), {"mode": "recommended"})

    def test_only_known_modes_can_be_asked_for(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_command("compaction", "maybe")
        self.assertEqual(caught.exception.code, 2)

    def test_an_unsaveable_choice_is_reported_without_changing_the_answer(self) -> None:
        (self.tmp / "file").write_text("", encoding="utf-8")
        self.env = dataclasses.replace(self.env, compaction_file=self.tmp / "file" / "x.json")
        code, out, _ = self.run_command("compaction", "default")
        self.assertEqual(code, 1)
        (payload,) = self.lines(out)
        self.assertIn("没能保存", str(payload["error"]))
        self.assertEqual(self.result("compaction"), {"mode": "recommended"})


class CompactionEnvTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "compaction.json"

    def test_recommended_injects_seventy_percent_and_leaves_a_users_override_alone(self) -> None:
        env = with_compaction_env({"PATH": "/bin"}, self.path)
        self.assertEqual(env[OVERRIDE_ENV], RECOMMENDED_LIMIT)
        custom = with_compaction_env({OVERRIDE_ENV: "740000"}, self.path)
        self.assertEqual(custom[OVERRIDE_ENV], "740000")

    def test_following_agy_default_injects_nothing_but_keeps_a_users_override(self) -> None:
        save_mode(self.path, "default")
        env = with_compaction_env({"PATH": "/bin"}, self.path)
        self.assertNotIn(OVERRIDE_ENV, env)
        custom = with_compaction_env({OVERRIDE_ENV: "740000"}, self.path)
        self.assertEqual(custom[OVERRIDE_ENV], "740000")

    def test_a_supervised_session_passes_the_threshold_and_respects_an_existing_env(self) -> None:
        agy = AgyProcess(FAKE_AGY, self.tmp / "events", Settings(), compaction_file=self.path)
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            subprocess, "Popen"
        ) as popen:
            agy.spawn(["--model", "m"])
        self.assertEqual(popen.call_args.kwargs["env"][OVERRIDE_ENV], RECOMMENDED_LIMIT)

        with mock.patch.dict(
            os.environ, {OVERRIDE_ENV: "740000"}, clear=True
        ), mock.patch.object(subprocess, "Popen") as popen:
            agy.spawn(["--model", "m"])
        self.assertEqual(popen.call_args.kwargs["env"][OVERRIDE_ENV], "740000")

        save_mode(self.path, "default")
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            subprocess, "Popen"
        ) as popen:
            agy.spawn(["--model", "m"])
        self.assertNotIn(OVERRIDE_ENV, popen.call_args.kwargs["env"])

    def test_an_unsupervised_terminal_session_gets_the_threshold_too(self) -> None:
        with (
            mock.patch.object(compaction, "COMPACTION_FILE", self.path),
            mock.patch.object(_platform, "exec_or_run") as run,
            mock.patch.object(cli_auto, "AGY_BIN", FAKE_AGY),
            mock.patch.dict(os.environ, {}, clear=True),
            self.assertRaises(SystemExit),
        ):
            run.side_effect = OSError("stop here")
            cli_auto._exec_agy(["-p", "hello"])
        self.assertEqual(run.call_args.args[2][OVERRIDE_ENV], RECOMMENDED_LIMIT)


if __name__ == "__main__":
    unittest.main()
