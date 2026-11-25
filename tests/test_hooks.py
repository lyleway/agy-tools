from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agylib import hooks
from agylib.hooks import HookConfigError

BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
HOOK_SCRIPT = BIN_DIR / "agy-auto-hook"
GUARD_SCRIPT = BIN_DIR / "agy-auto-guard"


class HookConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "config" / "hooks.json"

    def _load(self) -> dict[str, object]:
        loaded: dict[str, object] = json.loads(self.path.read_text(encoding="utf-8"))
        return loaded

    def test_install_creates_the_file_and_is_idempotent(self) -> None:
        self.assertTrue(hooks.install(self.path))
        self.assertEqual(self._load(), {"agy-auto": hooks.hook_entry()})
        self.assertFalse(hooks.install(self.path))

    def test_install_keeps_other_hooks_and_refreshes_a_stale_entry(self) -> None:
        other: dict[str, object] = {"audit": {"Stop": [{"type": "command", "command": "true"}]}}
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({**other, "agy-auto": {"Stop": []}}), encoding="utf-8")
        self.assertTrue(hooks.install(self.path))
        self.assertEqual(self._load(), {**other, "agy-auto": hooks.hook_entry()})

    def test_unreadable_config_is_never_overwritten(self) -> None:
        self.path.parent.mkdir(parents=True)
        for content in ("{not json", "[]"):
            self.path.write_text(content, encoding="utf-8")
            with self.assertRaises(HookConfigError):
                hooks.install(self.path)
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
                hooks.install(self.path)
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
        hooks.install(self.path)
        self.assertTrue(hooks.uninstall(self.path))
        self.assertFalse(self.path.exists())
        self.assertFalse(hooks.uninstall(self.path))

    def test_problem_reports_what_blocks_switching(self) -> None:
        script = Path(self._tmp.name) / "agy-auto-hook"
        self.assertIn("未安装", hooks.problem(self.path, script) or "")
        hooks.install(self.path)
        self.assertIn("不存在", hooks.problem(self.path, script) or "")
        script.write_text("#!/bin/sh\n", encoding="utf-8")
        self.assertIsNone(hooks.problem(self.path, script))
        self.path.write_text("{oops", encoding="utf-8")
        self.assertIn("读取不了", hooks.problem(self.path, script) or "")
        self.assertIn(str(self.path), hooks.problem(self.path, script) or "")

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
