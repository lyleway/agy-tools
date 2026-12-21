"""Shell start-up files: which file a shell reads and the marked blocks kept in it."""

from __future__ import annotations

import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from agylib.shell_rc import (
    Markers,
    Shell,
    all_shells,
    current_shell,
    defines_agy,
    has_block,
    put_block,
    read_rc,
    shell_named,
    strip_block,
    write_rc,
)
from tests.tmpdir import TempDirTestCase

MARKERS = Markers("# >>> tool >>>", "# <<< tool <<<")
POSIX_ONLY = unittest.skipIf(os.name == "nt", "Windows rewrites line ends and has no file modes")
BLOCK = "# >>> tool >>>\nagy() { echo hi; }\n# <<< tool <<<"


class ShellFileTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "home"
        self.home.mkdir()

    def test_the_shell_in_the_environment_decides_which_file_is_read(self) -> None:
        cases = {
            "/bin/zsh": Shell("zsh", self.home / ".zshrc"),
            "/usr/local/bin/fish": Shell("fish", self.home / ".config/fish/config.fish"),
            "/bin/bash": Shell("bash", self.home / ".bashrc"),
            "/bin/sh": Shell("bash", self.home / ".bashrc"),
        }
        for login, expected in cases.items():
            with self.subTest(login):
                self.assertEqual(current_shell(self.home, {"SHELL": login}), expected)

    def test_an_unknown_shell_gets_the_default_of_the_system(self) -> None:
        for env in ({}, {"SHELL": "/bin/tcsh"}, {"SHELL": "  "}):
            with self.subTest(env=env):
                self.assertEqual(current_shell(self.home, env).name, "zsh")
                self.assertEqual(current_shell(self.home, env, darwin=False).name, "bash")

    def test_zsh_reads_its_file_from_zdotdir_when_that_is_set(self) -> None:
        env = {"SHELL": "/bin/zsh", "ZDOTDIR": str(self.tmp / "dots")}
        self.assertEqual(current_shell(self.home, env).rc, self.tmp / "dots" / ".zshrc")

    def test_bash_on_macos_reads_its_profile_when_it_has_no_rc_file(self) -> None:
        (self.home / ".bash_profile").write_text("", encoding="utf-8")
        self.assertEqual(shell_named("bash", self.home, {}).rc, self.home / ".bash_profile")
        self.assertEqual(shell_named("bash", self.home, {}, darwin=False).rc, self.home / ".bashrc")
        (self.home / ".bashrc").write_text("", encoding="utf-8")
        self.assertEqual(shell_named("bash", self.home, {}).rc, self.home / ".bashrc")

    def test_every_file_a_block_may_be_in_is_listed_once(self) -> None:
        shells = all_shells(self.home, {"SHELL": "/bin/zsh"})
        self.assertEqual(
            [shell.rc for shell in shells],
            [
                self.home / ".zshrc",
                self.home / ".bashrc",
                self.home / ".config/fish/config.fish",
                self.home / ".bash_profile",
            ],
        )
        self.assertEqual([shell.name for shell in shells], ["zsh", "bash", "fish", "bash"])


class BlockTest(unittest.TestCase):
    def test_a_block_is_found_by_its_two_marker_lines(self) -> None:
        self.assertTrue(has_block(f"a\n{BLOCK}\nb\n", MARKERS))
        self.assertTrue(has_block(f"a\n  {BLOCK}  \n", MARKERS))
        self.assertFalse(has_block("a\nb\n", MARKERS))

    def test_a_marker_without_its_partner_is_no_block_and_is_left_alone(self) -> None:
        for text in ("# >>> tool >>>\nagy() {}\n", "agy() {}\n# <<< tool <<<\n"):
            with self.subTest(text=text):
                self.assertFalse(has_block(text, MARKERS))
                self.assertEqual(strip_block(text, MARKERS), text)

    def test_putting_a_block_after_the_text_leaves_one_blank_line_between(self) -> None:
        for before in ("a\nb\n", "a\nb", "a\nb\n\n\n"):
            with self.subTest(before=before):
                self.assertEqual(put_block(before, MARKERS, BLOCK), f"a\nb\n\n{BLOCK}\n")

    def test_putting_a_block_into_nothing_makes_the_block_the_file(self) -> None:
        self.assertEqual(put_block("", MARKERS, BLOCK), f"{BLOCK}\n")

    def test_putting_a_block_again_replaces_the_one_there_in_place(self) -> None:
        text = f"a\n\n{BLOCK}\n\nb\n"
        new = "# >>> tool >>>\nnew\n# <<< tool <<<"
        self.assertEqual(put_block(text, MARKERS, new), f"a\n\n{new}\n\nb\n")

    def test_stripping_what_was_put_after_the_text_gives_the_text_back(self) -> None:
        for original in ("a\nb\n", "export X=1\n\nalias ll='ls -l'\n"):
            with self.subTest(original=original):
                put = put_block(original, MARKERS, BLOCK)
                self.assertEqual(strip_block(put, MARKERS), original)

    def test_stripping_a_block_between_two_parts_keeps_them_apart_by_one_blank_line(self) -> None:
        self.assertEqual(strip_block(f"a\n\n{BLOCK}\n\nb\n", MARKERS), "a\n\nb\n")
        self.assertEqual(strip_block(f"a\n{BLOCK}\nb\n", MARKERS), "a\nb\n")

    def test_stripping_a_block_at_the_start_keeps_the_rest_whole(self) -> None:
        self.assertEqual(strip_block(f"{BLOCK}\na\n", MARKERS), "a\n")

    def test_a_file_that_is_only_the_block_becomes_empty(self) -> None:
        self.assertEqual(strip_block(f"{BLOCK}\n", MARKERS), "")

    def test_every_block_is_stripped_not_only_the_first(self) -> None:
        self.assertEqual(strip_block(f"a\n\n{BLOCK}\n\nb\n\n{BLOCK}\n", MARKERS), "a\n\nb\n")

    def test_text_outside_the_block_is_kept_byte_for_byte(self) -> None:
        text = f"\tindented  \r\nb\n{BLOCK}\n"
        self.assertEqual(strip_block(text, MARKERS), "\tindented  \r\nb\n")

    def test_another_tools_block_is_not_touched(self) -> None:
        other = "# >>> other >>>\nx\n# <<< other <<<"
        self.assertEqual(strip_block(f"{other}\n\n{BLOCK}\n", MARKERS), f"{other}\n")


class DefinesAgyTest(unittest.TestCase):
    def test_an_alias_a_function_or_a_bare_definition_is_the_users_own_agy(self) -> None:
        for line in (
            "alias agy=agy-auto",
            "alias agy='x'",
            "function agy { :; }",
            "function agy() { :; }",
            "agy() { :; }",
            "agy () { :; }",
            "  alias agy=x  ",
        ):
            with self.subTest(line):
                self.assertTrue(defines_agy(f"export A=1\n{line}\n", "zsh"))
                self.assertTrue(defines_agy(f"{line}\n", "bash"))

    def test_fish_has_its_own_ways_to_define_it(self) -> None:
        for line in ("function agy", "function agy --wraps agy", "alias agy 'x'", "alias agy=x"):
            with self.subTest(line):
                self.assertTrue(defines_agy(f"{line}\n", "fish"))
        self.assertTrue(defines_agy("abbr -a agy agy-auto\n", "fish"))

    def test_anything_else_is_not(self) -> None:
        for text in (
            "# alias agy=x\n",
            "alias agyx=1\nalias ag=agy\n",
            "agy_helper() { :; }\n",
            "export PATH=$PATH:~/agy\n",
            "",
        ):
            with self.subTest(text=text):
                self.assertFalse(defines_agy(text, "zsh"))

    def test_the_blocks_to_be_replaced_do_not_count_as_the_users_own(self) -> None:
        text = f"a\n{BLOCK}\n"
        self.assertTrue(defines_agy(text, "zsh"))
        self.assertFalse(defines_agy(text, "zsh", ignoring=[MARKERS]))
        self.assertTrue(defines_agy(f"{text}alias agy=x\n", "zsh", ignoring=[MARKERS]))


class ReadWriteTest(TempDirTestCase):
    def test_a_file_that_is_not_there_reads_as_empty(self) -> None:
        self.assertEqual(read_rc(self.tmp / "none"), "")

    def test_a_write_makes_the_file_hold_the_text_and_leaves_nothing_beside_it(self) -> None:
        rc = self.tmp / "dir" / ".zshrc"
        write_rc(rc, "a\nb\n")
        self.assertEqual(read_rc(rc), "a\nb\n")
        self.assertEqual([entry.name for entry in rc.parent.iterdir()], [".zshrc"])

    @POSIX_ONLY
    def test_bytes_that_are_no_utf8_come_back_as_they_were(self) -> None:
        rc = self.tmp / ".zshrc"
        rc.write_bytes(b"# caf\xe9\nalias x=1\n")
        write_rc(rc, read_rc(rc) + "more\n")
        self.assertEqual(rc.read_bytes(), b"# caf\xe9\nalias x=1\nmore\n")

    @POSIX_ONLY
    def test_the_permissions_of_the_file_are_kept(self) -> None:
        rc = self.tmp / ".zshrc"
        rc.write_text("a\n", encoding="utf-8")
        rc.chmod(0o600)
        write_rc(rc, "b\n")
        self.assertEqual(stat.S_IMODE(rc.stat().st_mode), 0o600)

    @unittest.skipIf(os.name == "nt", "symbolic links need privileges on Windows")
    def test_a_link_to_a_dotfile_stays_a_link_and_the_dotfile_changes(self) -> None:
        dots = self.tmp / "dotfiles"
        dots.mkdir()
        real = dots / "zshrc"
        real.write_text("a\n", encoding="utf-8")
        link = self.tmp / ".zshrc"
        link.symlink_to(real)
        write_rc(link, "b\n")
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(encoding="utf-8"), "b\n")

    def test_a_failed_write_leaves_the_file_and_no_stray_file(self) -> None:
        rc = self.tmp / ".zshrc"
        rc.write_text("a\n", encoding="utf-8")
        with (
            mock.patch.object(Path, "replace", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            write_rc(rc, "b\n")
        self.assertEqual(read_rc(rc), "a\n")
        self.assertEqual([entry.name for entry in self.tmp.iterdir()], [".zshrc"])


if __name__ == "__main__":
    unittest.main()
