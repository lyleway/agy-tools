"""The terminal commands: linked into the command folder, and `agy` going through agy-auto."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from collections.abc import Mapping
from pathlib import Path

from agylib.shell_rc import Markers, read_rc
from agylib.terminal_setup import (
    COMMANDS,
    MARKERS,
    AgyState,
    LinkState,
    TerminalEnv,
    TerminalError,
    install,
    plan_rc,
    status,
    uninstall,
    with_wrapper,
)
from tests.tmpdir import TempDirTestCase

ZSH_FUNCTION = """agy() {
  if [ -x "$HOME/.local/bin/agy-auto" ]; then
    "$HOME/.local/bin/agy-auto" "$@"
  else
    command agy "$@"
  fi
}"""


# Windows has no such setup, and a link needs a privilege there.
POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the commands are linked")


class TerminalTestCase(TempDirTestCase):
    shell = "/bin/zsh"

    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.source = self.tmp / "installation" / "bin"
        self.source.mkdir(parents=True)
        for name in COMMANDS:
            (self.source / name).write_text("#!/bin/sh\n", encoding="utf-8")
        self.command_dir = self.home / ".local" / "bin"
        self.rc = self.home / ".zshrc"

    def env(
        self,
        *,
        command_dir: Path | None = None,
        environ: Mapping[str, str] | None = None,
        supported: bool = True,
    ) -> TerminalEnv:
        return TerminalEnv(
            home=self.home,
            environ=environ or {"SHELL": self.shell, "PATH": "/usr/bin"},
            source_dir=self.source,
            command_dir=command_dir or self.command_dir,
            darwin=True,
            supported=supported,
        )

    def link_of(self, name: str) -> Path:
        return self.command_dir / name


class StatusTest(TerminalTestCase):
    def test_a_machine_without_anything_set_up_is_plain_with_the_commands_missing(self) -> None:
        found = status(self.env())
        self.assertEqual(dict(found.commands), dict.fromkeys(COMMANDS, LinkState.MISSING))
        self.assertEqual(found.agy, AgyState.PLAIN)
        self.assertEqual((found.shell.name, found.shell.rc), ("zsh", self.rc))
        self.assertFalse(found.on_path)

    def test_the_command_folder_is_on_the_path_when_the_shell_searches_it(self) -> None:
        path = os.pathsep.join(["/usr/bin", f"{self.command_dir}{os.sep}"])
        self.assertTrue(status(self.env(environ={"SHELL": self.shell, "PATH": path})).on_path)

    def test_an_agy_of_the_users_own_is_reported_as_custom(self) -> None:
        self.rc.write_text("alias agy='agy --yolo'\n", encoding="utf-8")
        self.assertEqual(status(self.env()).agy, AgyState.CUSTOM)

    def test_an_own_agy_that_already_runs_agy_auto_is_reported_as_that(self) -> None:
        for text in (
            "alias agy=agy-auto\n",
            "alias agy='agy-auto --yolo'\n",
            'alias agy="$HOME/.local/bin/agy-auto"\n',
            'agy() {\n  agy-auto "$@"\n}\n',
        ):
            with self.subTest(text=text):
                self.rc.write_text(text, encoding="utf-8")
                found = status(self.env()).agy
                self.assertEqual(found, AgyState.CUSTOM_AUTO)
                self.assertEqual(found.value, "custom-auto")

    def test_the_json_the_app_reads_names_each_part(self) -> None:
        self.assertEqual(
            status(self.env()).to_json(),
            {
                "commands": dict.fromkeys(COMMANDS, "missing"),
                "agy": "plain",
                "shell": "zsh",
                "rc_file": str(self.rc),
                "command_dir": str(self.command_dir),
                "on_path": False,
            },
        )


@POSIX_ONLY
class InstallTest(TerminalTestCase):
    def test_the_commands_are_linked_and_agy_runs_agy_auto(self) -> None:
        found = install(self.env())
        self.assertEqual(dict(found.commands), dict.fromkeys(COMMANDS, LinkState.LINKED))
        self.assertEqual(found.agy, AgyState.WRAPPED)
        for name in COMMANDS:
            self.assertEqual(self.link_of(name).resolve(), (self.source / name).resolve())
        self.assertEqual(read_rc(self.rc), f"{MARKERS.start}\n{ZSH_FUNCTION}\n{MARKERS.end}\n")

    def test_what_the_file_held_stays_and_the_function_comes_after_it(self) -> None:
        self.rc.write_text("export A=1\n", encoding="utf-8")
        install(self.env())
        self.assertEqual(
            read_rc(self.rc), f"export A=1\n\n{MARKERS.start}\n{ZSH_FUNCTION}\n{MARKERS.end}\n"
        )

    def test_a_second_setup_changes_nothing(self) -> None:
        install(self.env())
        before = read_rc(self.rc), self.rc.stat().st_mtime_ns
        links = {name: self.link_of(name).readlink() for name in COMMANDS}
        found = install(self.env())
        self.assertEqual((read_rc(self.rc), self.rc.stat().st_mtime_ns), before)
        self.assertEqual({name: self.link_of(name).readlink() for name in COMMANDS}, links)
        self.assertEqual(found.agy, AgyState.WRAPPED)

    def test_a_function_that_names_another_place_is_brought_up_to_date(self) -> None:
        install(self.env(command_dir=self.home / "old" / "bin"))
        install(self.env())
        self.assertEqual(read_rc(self.rc).count(MARKERS.start), 1)
        self.assertIn('"$HOME/.local/bin/agy-auto" "$@"', read_rc(self.rc))
        self.assertNotIn("old", read_rc(self.rc))

    def test_a_command_folder_outside_the_home_is_written_in_full(self) -> None:
        elsewhere = self.tmp / "tools"
        install(self.env(command_dir=elsewhere))
        self.assertIn(f'"{elsewhere}/agy-auto" "$@"', read_rc(self.rc))

    def test_fish_gets_its_own_function_in_its_own_file(self) -> None:
        self.shell = "/usr/bin/fish"
        install(self.env())
        config = self.home / ".config" / "fish" / "config.fish"
        self.assertEqual(
            read_rc(config),
            f"{MARKERS.start}\nfunction agy --wraps agy\n"
            '  if test -x "$HOME/.local/bin/agy-auto"\n'
            '    "$HOME/.local/bin/agy-auto" $argv\n'
            "  else\n    command agy $argv\n  end\nend\n"
            f"{MARKERS.end}\n",
        )

    def test_a_link_to_another_copy_of_a_command_is_moved_to_this_one(self) -> None:
        self.command_dir.mkdir(parents=True)
        self.link_of("agy-auto").symlink_to(self.tmp / "old" / "bin" / "agy-auto")
        self.assertEqual(status(self.env()).commands["agy-auto"], LinkState.STALE)
        found = install(self.env())
        self.assertEqual(found.commands["agy-auto"], LinkState.LINKED)
        self.assertEqual(self.link_of("agy-auto").resolve(), (self.source / "agy-auto").resolve())

    def test_something_else_in_the_way_is_left_alone_and_said_so(self) -> None:
        self.command_dir.mkdir(parents=True)
        self.link_of("agy-core").write_text("mine\n", encoding="utf-8")
        other = self.tmp / "other-tool"
        other.write_text("", encoding="utf-8")
        self.link_of("agy-auto").symlink_to(other)
        found = install(self.env())
        self.assertEqual(dict(found.commands), dict.fromkeys(COMMANDS, LinkState.BLOCKED))
        self.assertEqual(self.link_of("agy-core").read_text(encoding="utf-8"), "mine\n")
        self.assertEqual(self.link_of("agy-auto").resolve(), other.resolve())

    def test_the_users_own_agy_stays_and_the_commands_are_still_linked(self) -> None:
        self.rc.write_text("alias agy='agy --yolo'\n", encoding="utf-8")
        found = install(self.env())
        self.assertEqual(found.agy, AgyState.CUSTOM)
        self.assertEqual(read_rc(self.rc), "alias agy='agy --yolo'\n")
        self.assertEqual(dict(found.commands), dict.fromkeys(COMMANDS, LinkState.LINKED))

    def test_an_own_alias_that_already_runs_agy_auto_gets_the_commands_and_no_wrapper(
        self,
    ) -> None:
        self.rc.write_text("alias agy=agy-auto\n", encoding="utf-8")
        found = install(self.env())
        self.assertEqual(found.agy, AgyState.CUSTOM_AUTO)
        self.assertEqual(read_rc(self.rc), "alias agy=agy-auto\n")
        self.assertEqual(dict(found.commands), dict.fromkeys(COMMANDS, LinkState.LINKED))

    def test_commands_that_are_not_there_stop_the_setup_before_anything_is_written(self) -> None:
        (self.source / "agy-core").unlink()
        with self.assertRaises(TerminalError) as caught:
            install(self.env())
        self.assertIn("找不到", str(caught.exception))
        self.assertFalse(self.rc.exists())
        self.assertFalse(self.command_dir.exists())

    def test_a_folder_name_that_cannot_be_written_in_a_shell_stops_the_setup_whole(self) -> None:
        with self.assertRaises(TerminalError) as caught:
            install(self.env(command_dir=self.home / 'a"b'))
        self.assertIn("特殊符号", str(caught.exception))
        self.assertFalse(self.rc.exists())
        self.assertFalse((self.home / 'a"b').exists())

    def test_a_place_that_cannot_be_written_is_reported_in_plain_words(self) -> None:
        self.command_dir.parent.mkdir(parents=True)
        self.command_dir.write_text("a file where the folder should be\n", encoding="utf-8")
        with self.assertRaises(TerminalError) as caught:
            install(self.env())
        self.assertIn("没能写入", str(caught.exception))


@POSIX_ONLY
class UninstallTest(TerminalTestCase):
    def test_setting_up_and_taking_away_leaves_the_file_as_it_was(self) -> None:
        original = "export A=1\n\nalias ll='ls -l'\n"
        self.rc.write_text(original, encoding="utf-8")
        install(self.env())
        found = uninstall(self.env())
        self.assertEqual(read_rc(self.rc), original)
        self.assertEqual(found.agy, AgyState.PLAIN)
        self.assertEqual(dict(found.commands), dict.fromkeys(COMMANDS, LinkState.MISSING))

    def test_the_function_goes_from_every_shell_file_it_is_in(self) -> None:
        bashrc = self.home / ".bashrc"
        block = f"{MARKERS.start}\nagy() {':; }'}\n{MARKERS.end}\n"
        bashrc.write_text(f"a\n\n{block}", encoding="utf-8")
        self.rc.write_text(block, encoding="utf-8")
        uninstall(self.env())
        self.assertEqual(read_rc(bashrc), "a\n")
        self.assertEqual(read_rc(self.rc), "")

    def test_only_links_that_are_ours_are_removed(self) -> None:
        self.command_dir.mkdir(parents=True)
        self.link_of("agy-core").write_text("mine\n", encoding="utf-8")
        install(self.env())
        uninstall(self.env())
        self.assertFalse(self.link_of("agy-auto").is_symlink())
        self.assertEqual(self.link_of("agy-core").read_text(encoding="utf-8"), "mine\n")

    def test_a_link_to_a_moved_copy_goes_too(self) -> None:
        self.command_dir.mkdir(parents=True)
        self.link_of("agy-auto").symlink_to(self.tmp / "old" / "bin" / "agy-auto")
        uninstall(self.env())
        self.assertFalse(self.link_of("agy-auto").is_symlink())

    def test_nothing_set_up_means_nothing_is_created(self) -> None:
        uninstall(self.env())
        self.assertEqual(list(self.home.iterdir()), [])


class UnsupportedTest(TerminalTestCase):
    def test_a_system_without_terminals_of_this_kind_is_told_so(self) -> None:
        for action in (install, uninstall):
            with self.subTest(action.__name__), self.assertRaises(TerminalError) as caught:
                action(self.env(supported=False))
            self.assertIn("Windows", str(caught.exception))


class WrapperTextTest(TerminalTestCase):
    def test_the_users_own_agy_gets_no_function(self) -> None:
        shell = status(self.env()).shell
        self.assertIsNone(with_wrapper("agy() { :; }\n", shell, self.env()))

    def test_a_plan_tells_whether_the_own_agy_command_already_runs_agy_auto(self) -> None:
        self.rc.write_text("alias agy=agy-auto\n", encoding="utf-8")
        planned = plan_rc(self.env())
        self.assertTrue(planned.custom)
        self.assertTrue(planned.runs_auto)
        self.rc.write_text("alias agy='agy --yolo'\n", encoding="utf-8")
        planned = plan_rc(self.env())
        self.assertTrue(planned.custom)
        self.assertFalse(planned.runs_auto)


OTHER = Markers("# >>> other >>>", "# <<< other <<<")
OTHER_BLOCK = f"{OTHER.start}\nagy() {{ :; }}\n{OTHER.end}\n"
OUR_BLOCK = f"{MARKERS.start}\n{ZSH_FUNCTION}\n{MARKERS.end}\n"


@POSIX_ONLY
class ReplacingTest(TerminalTestCase):
    """Another tool's block can be taken over in the same step as the setup."""

    def test_an_agy_inside_the_block_being_replaced_is_not_the_users_own(self) -> None:
        self.rc.write_text(OTHER_BLOCK, encoding="utf-8")
        found = install(self.env(), replacing=[OTHER])
        self.assertEqual(found.agy, AgyState.WRAPPED)
        self.assertEqual(read_rc(self.rc), OUR_BLOCK)

    def test_the_same_block_not_replaced_is_taken_for_the_users_own(self) -> None:
        self.rc.write_text(OTHER_BLOCK, encoding="utf-8")
        found = install(self.env())
        self.assertEqual(found.agy, AgyState.CUSTOM)
        self.assertEqual(read_rc(self.rc), OTHER_BLOCK)

    def test_what_surrounds_the_replaced_block_stays(self) -> None:
        self.rc.write_text(f"export A=1\n\n{OTHER_BLOCK}\nexport B=2\n", encoding="utf-8")
        install(self.env(), replacing=[OTHER])
        self.assertEqual(read_rc(self.rc), f"export A=1\n\nexport B=2\n\n{OUR_BLOCK}")

    def test_the_block_goes_from_every_shell_file_but_the_function_only_into_the_current_one(
        self,
    ) -> None:
        bashrc = self.home / ".bashrc"
        bashrc.write_text(f"a\n\n{OTHER_BLOCK}", encoding="utf-8")
        self.rc.write_text(OTHER_BLOCK, encoding="utf-8")
        install(self.env(), replacing=[OTHER])
        self.assertEqual(read_rc(bashrc), "a\n")
        self.assertEqual(read_rc(self.rc), OUR_BLOCK)

    def test_planning_works_out_the_files_and_writes_none(self) -> None:
        self.rc.write_text(OTHER_BLOCK, encoding="utf-8")
        planned = plan_rc(self.env(), [OTHER])
        self.assertEqual(planned.texts, {self.rc: OUR_BLOCK})
        self.assertFalse(planned.custom)
        self.assertEqual(read_rc(self.rc), OTHER_BLOCK)
        self.assertFalse(self.command_dir.exists())

    def test_the_users_own_agy_is_reported_and_the_block_still_goes(self) -> None:
        self.rc.write_text(f"alias agy='agy --yolo'\n\n{OTHER_BLOCK}", encoding="utf-8")
        planned = plan_rc(self.env(), [OTHER])
        self.assertTrue(planned.custom)
        self.assertEqual(planned.texts, {self.rc: "alias agy='agy --yolo'\n"})

    def test_nothing_to_replace_and_nothing_to_change_plans_nothing(self) -> None:
        install(self.env())
        self.assertEqual(plan_rc(self.env()).texts, {})


@unittest.skipUnless(shutil.which("bash") and Path("/bin/zsh").exists(), "needs bash and zsh")
class FunctionBehaviourTest(TerminalTestCase):
    """Real shells run the text we write: arguments arrive whole; a missing link falls back."""

    def run_function(self, shell: str, *args: str, linked: bool) -> str:
        self.shell = f"/bin/{shell}"
        fake_bin = self.tmp / f"fake-bin-{shell}-{linked}"
        fake_bin.mkdir()
        real = fake_bin / "agy"
        real.write_text('#!/bin/sh\necho "real:$#:$*"\n', encoding="utf-8")
        real.chmod(0o755)
        (self.source / "agy-auto").write_text('#!/bin/sh\necho "auto:$#:$*"\n', encoding="utf-8")
        (self.source / "agy-auto").chmod(0o755)
        install(self.env())
        if not linked:
            self.link_of("agy-auto").unlink()
        rc = status(self.env()).shell.rc
        script = f'. "{rc}"; agy {" ".join(args)}'
        done = subprocess.run(
            [f"/bin/{shell}" if shell == "zsh" else "bash", "-c", script],
            env={"HOME": str(self.home), "PATH": f"{fake_bin}:/usr/bin:/bin"},
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def test_the_arguments_reach_agy_auto_whole(self) -> None:
        for shell in ("bash", "zsh"):
            with self.subTest(shell):
                out = self.run_function(shell, "'two words'", "plain", linked=True)
                self.assertEqual(out, "auto:2:two words plain")

    def test_without_the_link_the_real_agy_runs(self) -> None:
        for shell in ("bash", "zsh"):
            with self.subTest(shell):
                out = self.run_function(shell, "'two words'", "plain", linked=False)
                self.assertEqual(out, "real:2:two words plain")


if __name__ == "__main__":
    unittest.main()
