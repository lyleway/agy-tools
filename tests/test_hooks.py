from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agylib import hooks
from agylib._platform import darwin
from agylib.hooks import HookConfigError
from agylib.skills import SKILLS
from tests.support import hook_answering_commands, hook_scripts_current
from tests.tmpdir import TempDirTestCase

BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
HOOK_SCRIPT = BIN_DIR / "agy-auto-hook"
GUARD_SCRIPT = BIN_DIR / "agy-auto-guard"


class HookConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "config" / "hooks.json"
        self.hook_bin = Path(self._tmp.name) / "agy-auto-hook"

    def _load(self) -> dict[str, object]:
        loaded: dict[str, object] = json.loads(self.path.read_text(encoding="utf-8"))
        return loaded

    def test_install_creates_the_file_and_is_idempotent(self) -> None:
        self.assertTrue(hooks.install(self.path, hook_bin=self.hook_bin))
        self.assertEqual(self._load(), {"agy-auto": hooks.hook_entry()})
        self.assertFalse(hooks.install(self.path, hook_bin=self.hook_bin))

    def test_install_keeps_other_hooks_and_refreshes_a_stale_entry(self) -> None:
        other: dict[str, object] = {"audit": {"Stop": [{"type": "command", "command": "true"}]}}
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({**other, "agy-auto": {"Stop": []}}), encoding="utf-8")
        self.assertTrue(hooks.install(self.path, hook_bin=self.hook_bin))
        self.assertEqual(self._load(), {**other, "agy-auto": hooks.hook_entry()})

    def test_unreadable_config_is_never_overwritten(self) -> None:
        self.path.parent.mkdir(parents=True)
        for content in ("{not json", "[]"):
            self.path.write_text(content, encoding="utf-8")
            with self.assertRaises(HookConfigError):
                hooks.install(self.path, hook_bin=self.hook_bin)
            with self.assertRaises(HookConfigError):
                hooks.uninstall(self.path)
            self.assertEqual(self.path.read_text(encoding="utf-8"), content)

    def test_the_explanation_leaves_out_the_file_and_its_format_but_keeps_them_as_detail(
        self,
    ) -> None:
        self.path.parent.mkdir(parents=True)
        for content in ("{not json", "[]"):
            self.path.write_text(content, encoding="utf-8")
            with self.assertRaises(HookConfigError) as caught:
                hooks.install(self.path, hook_bin=self.hook_bin)
            self.assertNotIn(str(self.path), str(caught.exception))
            self.assertIn(str(self.path), caught.exception.detail)

    def test_uninstall_removes_only_our_entry(self) -> None:
        other: dict[str, object] = {"audit": {"Stop": []}}
        self.path.parent.mkdir(parents=True)
        self.path.write_text(
            json.dumps({**other, "agy-auto": hooks.hook_entry()}), encoding="utf-8"
        )
        self.assertTrue(hooks.uninstall(self.path))
        self.assertEqual(self._load(), other)
        self.assertFalse(hooks.uninstall(self.path))

    def test_uninstall_deletes_a_file_that_would_be_empty(self) -> None:
        hooks.install(self.path, hook_bin=self.hook_bin)
        self.assertTrue(hooks.uninstall(self.path))
        self.assertFalse(self.path.exists())
        self.assertFalse(hooks.uninstall(self.path))

    def test_problem_reports_what_blocks_switching(self) -> None:
        script = Path(self._tmp.name) / "local-bin" / "agy-auto-hook"
        self.assertIn("未安装", hooks.problem(self.path, script) or "")
        hooks.install(self.path, hook_bin=self.hook_bin)
        self.assertIn("不存在", hooks.problem(self.path, script) or "")
        script.parent.mkdir(parents=True)
        script.write_text("#!/bin/sh\n", encoding="utf-8")
        with hook_scripts_current(True):
            self.assertIsNone(hooks.problem(self.path, script))
            self.path.write_text("{oops", encoding="utf-8")
            self.assertIn("读取不了", hooks.problem(self.path, script) or "")
            self.assertIn(str(self.path), hooks.problem(self.path, script) or "")

    def test_scripts_that_are_no_longer_the_bundled_ones_are_reported_as_outdated(self) -> None:
        hooks.install(self.path, hook_bin=self.hook_bin)
        with hook_scripts_current(False):
            message = hooks.problem(self.path, self.hook_bin) or ""
        self.assertIn("脚本已过期", message)
        self.assertIn("--install-hook", message)

    def test_an_entry_from_an_older_install_is_reported_as_outdated_not_missing(self) -> None:
        script = Path(self._tmp.name) / "agy-auto-hook"
        script.write_text("#!/bin/sh\n", encoding="utf-8")
        self.path.parent.mkdir(parents=True)
        older = {"agy-auto": {"Stop": hooks.hook_entry()["Stop"]}}
        self.path.write_text(json.dumps(older), encoding="utf-8")
        message = hooks.problem(self.path, script) or ""
        self.assertIn("已过期", message)
        self.assertNotIn("未安装", message)

    def test_the_entry_covers_stop_and_the_guard_and_each_command_fails_open(self) -> None:
        entry = hooks.hook_entry()
        self.assertEqual(sorted(entry), ["PreInvocation", "Stop"])
        if sys.platform == "win32":
            for event, subcmd in (("Stop", "stop"), ("PreInvocation", "guard")):
                with self.subTest(event=event):
                    command = json.dumps(entry[event])
                    self.assertIn(f'agy-hook.exe\\" {subcmd}', command)
                    self.assertIn("else (echo {})", command)
        else:
            for event, script in (("Stop", "agy-auto-hook"), ("PreInvocation", "agy-auto-guard")):
                with self.subTest(event=event):
                    command = json.dumps(entry[event])
                    self.assertIn(f"[ -x ~/.local/bin/{script} ]", command)
                    self.assertIn("|| echo '{}'", command)


class HookSkillsTest(TempDirTestCase):
    """The skills of the session commands are installed, removed and checked with the hook."""

    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "config" / "hooks.json"
        self.script = self.tmp / "agy-auto-hook"
        self.script.write_text("#!/bin/sh\n", encoding="utf-8")
        self.skills_dir = self.tmp / "skills"

    def install(self) -> bool:
        return hooks.install(self.path, self.script, skills_dir=self.skills_dir)

    def skill_installed(self) -> bool:
        return (self.skills_dir / SKILLS[0].folder / "SKILL.md").is_file()

    def test_the_skills_arrive_with_the_hook_and_are_counted_as_a_change_on_their_own(self) -> None:
        with hook_answering_commands(True):
            self.assertTrue(self.install())
            self.assertTrue(self.skill_installed())
            self.assertFalse(self.install())
            shutil.rmtree(self.skills_dir)
            self.assertTrue(self.install())
            self.assertTrue(self.skill_installed())

    def test_without_a_skills_dir_the_skills_are_left_alone(self) -> None:
        with hook_answering_commands(True):
            hooks.install(self.path, self.script)
            self.assertFalse(self.skills_dir.exists())
            self.assertIsNone(hooks.problem(self.path, self.script))

    def test_where_the_hook_does_not_answer_commands_there_are_no_skills_to_want(self) -> None:
        with hook_answering_commands(False):
            self.install()
            self.assertFalse(self.skills_dir.exists())
            self.assertIsNone(hooks.problem(self.path, self.script, self.skills_dir))

    def test_an_unreadable_config_stops_before_any_skill_is_written(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{oops", encoding="utf-8")
        with hook_answering_commands(True), self.assertRaises(HookConfigError):
            self.install()
        self.assertFalse(self.skills_dir.exists())

    def test_uninstall_takes_the_skills_too_and_counts_them_as_a_change(self) -> None:
        with hook_answering_commands(True):
            self.install()
            self.assertTrue(hooks.uninstall(self.path, skills_dir=self.skills_dir))
            self.assertFalse(self.path.exists())
            self.assertFalse(self.skills_dir.exists())
            self.install()
            self.path.unlink()
            self.assertTrue(hooks.uninstall(self.path, skills_dir=self.skills_dir))
            self.assertFalse(hooks.uninstall(self.path, skills_dir=self.skills_dir))

    def test_a_missing_skill_is_a_problem_the_hook_install_fixes(self) -> None:
        with hook_answering_commands(True):
            hooks.install(self.path, self.script)
            self.assertIn(
                "--install-hook", hooks.problem(self.path, self.script, self.skills_dir) or ""
            )
            self.install()
            self.assertIsNone(hooks.problem(self.path, self.script, self.skills_dir))

    def test_a_hook_problem_is_reported_before_a_skill_problem(self) -> None:
        with hook_answering_commands(True):
            self.assertIn("未安装", hooks.problem(self.path, self.script, self.skills_dir) or "")


@unittest.skipIf(sys.platform == "win32", "POSIX shell hook scripts")
class HookEnsureTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.hook_bin = Path(self._tmp.name) / "local-bin" / "agy-auto-hook"
        self.guard_bin = self.hook_bin.with_name("agy-auto-guard")

    def test_both_scripts_are_installed_executable(self) -> None:
        darwin.ensure_hook_installed(self.hook_bin)
        self.assertEqual(self.hook_bin.read_bytes(), HOOK_SCRIPT.read_bytes())
        self.assertEqual(self.guard_bin.read_bytes(), GUARD_SCRIPT.read_bytes())
        self.assertTrue(os.access(self.hook_bin, os.X_OK))
        self.assertTrue(os.access(self.guard_bin, os.X_OK))

    def test_a_dangling_symlink_is_replaced_by_a_real_script(self) -> None:
        self.hook_bin.parent.mkdir(parents=True)
        self.hook_bin.symlink_to(Path(self._tmp.name) / "gone" / "agy-auto-hook")
        darwin.ensure_hook_installed(self.hook_bin)
        self.assertTrue(self.hook_bin.is_file())
        self.assertFalse(self.hook_bin.is_symlink())
        self.assertEqual(self.hook_bin.read_bytes(), HOOK_SCRIPT.read_bytes())

    def test_an_up_to_date_script_is_left_alone(self) -> None:
        self.hook_bin.parent.mkdir(parents=True)
        self.hook_bin.write_bytes(HOOK_SCRIPT.read_bytes())
        darwin.ensure_hook_installed(self.hook_bin)
        self.assertEqual(self.hook_bin.read_bytes(), HOOK_SCRIPT.read_bytes())

    def test_installed_scripts_are_current_until_one_differs_vanishes_or_loses_its_execute_bit(
        self,
    ) -> None:
        self.assertFalse(darwin.hook_scripts_current(self.hook_bin))
        darwin.ensure_hook_installed(self.hook_bin)
        self.assertTrue(darwin.hook_scripts_current(self.hook_bin))
        self.guard_bin.chmod(0o644)
        self.assertFalse(darwin.hook_scripts_current(self.hook_bin))
        darwin.ensure_hook_installed(self.hook_bin)
        self.assertTrue(darwin.hook_scripts_current(self.hook_bin))
        self.hook_bin.write_bytes(HOOK_SCRIPT.read_bytes() + b"# older\n")
        self.hook_bin.chmod(0o755)
        self.assertFalse(darwin.hook_scripts_current(self.hook_bin))
        darwin.ensure_hook_installed(self.hook_bin)
        self.guard_bin.unlink()
        self.assertFalse(darwin.hook_scripts_current(self.hook_bin))

    def test_with_nothing_bundled_there_is_no_verdict_against_the_installed_scripts(self) -> None:
        with mock.patch.object(
            darwin, "_hook_script_source", side_effect=lambda name: Path(self._tmp.name) / name
        ):
            self.assertTrue(darwin.hook_scripts_current(self.hook_bin))

    def test_a_missing_source_leaves_the_destination_alone(self) -> None:
        with mock.patch.object(
            darwin, "_hook_script_source", side_effect=lambda name: Path(self._tmp.name) / name
        ):
            darwin.ensure_hook_installed(self.hook_bin)
        self.assertFalse(self.hook_bin.exists())


@unittest.skipIf(sys.platform == "win32", "POSIX shell hook script")
class HookScriptTest(unittest.TestCase):
    def _run(self, payload: str, events_file: Path | None) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items() if k != hooks.EVENTS_ENV}
        if events_file is not None:
            env[hooks.EVENTS_ENV] = str(events_file)
        return subprocess.run(
            [str(HOOK_SCRIPT)], input=payload, env=env, capture_output=True, text=True, check=True
        )

    def test_supervised_session_gets_one_line_per_event(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            events = Path(tmp) / "events.jsonl"
            multi_line = json.dumps({"hookEventName": "Stop", "error": "a\nb"}, indent=2)
            first = self._run(multi_line, events)
            self._run('{"hookEventName": "Stop"}\n', events)
            self.assertEqual(json.loads(first.stdout), {})
            lines = events.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0])["hookEventName"], "Stop")

    def test_unsupervised_session_is_untouched(self) -> None:
        result = self._run('{"hookEventName": "Stop"}', None)
        self.assertEqual(json.loads(result.stdout), {})
        self.assertEqual(result.stderr, "")

    def test_a_vanished_events_dir_never_breaks_agy(self) -> None:
        result = subprocess.run(
            [str(HOOK_SCRIPT)],
            input="{}",
            env={**os.environ, hooks.EVENTS_ENV: "/nonexistent/dir/events.jsonl"},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.stdout.strip().splitlines()[-1], "{}")


@unittest.skipIf(sys.platform == "win32", "POSIX shell guard script")
class GuardScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name) / "home"
        self.home.mkdir()

    def _run(self, env: dict[str, str], path: str) -> subprocess.CompletedProcess[str]:
        inherited = {
            key: value
            for key, value in os.environ.items()
            if key not in (hooks.EVENTS_ENV, hooks.PASSTHROUGH_ENV)
        }
        return subprocess.run(
            [str(GUARD_SCRIPT)],
            input='{"hookEventName": "PreInvocation", "conversationId": "c1"}',
            # A private HOME keeps any journal or marker the guard writes out of the real state.
            env={**inherited, **env, "HOME": str(self.home), "PATH": path},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_supervised_and_deliberately_unsupervised_sessions_are_answered_without_python(
        self,
    ) -> None:
        cat = shutil.which("cat")
        self.assertIsNotNone(cat)
        tools = Path(self._tmp.name) / "tools"
        tools.mkdir()
        (tools / "cat").symlink_to(str(cat))
        # Only `cat` is reachable, so any attempt to start the guard's Python would fail.
        for name in (hooks.EVENTS_ENV, hooks.PASSTHROUGH_ENV):
            with self.subTest(env=name):
                result = self._run({name: "x"}, str(tools))
                self.assertEqual(
                    (result.returncode, result.stdout.strip(), result.stderr), (0, "{}", "")
                )

    def test_a_plain_session_is_handed_to_the_guard_which_answers_a_json_object(self) -> None:
        result = self._run({}, os.environ["PATH"])
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIsInstance(json.loads(result.stdout), dict)

    def test_the_guard_does_not_load_the_supervisor(self) -> None:
        # Every model call of a plain session runs the guard; importing the supervisor's
        # modules there costs about as much as the rest of the hook together.
        code = (
            "import runpy, sys\n"
            "sys.argv = ['agy-auto', '--guard']\n"
            "try:\n"
            f"    runpy.run_path({str(BIN_DIR / 'agy-auto')!r}, run_name='__main__')\n"
            "except SystemExit:\n"
            "    pass\n"
            "print('agylib.cli_auto' in sys.modules, file=sys.stderr)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            input="{}",
            env={**os.environ, "HOME": str(self.home)},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.stderr.strip(), "False")
        self.assertIsInstance(json.loads(result.stdout), dict)


if __name__ == "__main__":
    unittest.main()
