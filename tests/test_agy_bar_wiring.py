"""Where agy-bar is wired into agy, and what is left of each file once it is taken out."""

from __future__ import annotations

import json

from agylib.agy_bar_files import Layout, read_object_file
from agylib.agy_bar_wiring import (
    bar_skills,
    footprint,
    has_bar_shim,
    hooks_without_bar,
    settings_without_bar,
    shell_files,
)
from tests.agy_bar_fixture import MACOS_ONLY, unpack
from tests.tmpdir import TempDirTestCase

ZSH = {"SHELL": "/bin/zsh", "PATH": "/usr/bin"}
BASH = {"SHELL": "/bin/bash", "PATH": "/usr/bin"}


@MACOS_ONLY
class WiringTestCase(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.layout = Layout(self.tmp)

    def install(self, scenario: str) -> None:
        unpack(scenario, self.tmp)

    def cleaned_settings(self, previous: dict[str, object] | None = None) -> dict[str, object]:
        """agy's settings as the migration would leave them (agy-bar's own notes by default)."""
        text = self.layout.settings_file.read_text(encoding="utf-8")
        notes = (
            previous
            if previous is not None
            else read_object_file(self.layout.previous_settings_file)
        )
        found = json.loads(settings_without_bar(text, notes))
        assert isinstance(found, dict)
        return found


class FootprintTest(WiringTestCase):
    def test_a_machine_without_agy_bar_has_no_footprint(self) -> None:
        found = footprint(self.layout, ZSH, darwin=True)
        self.assertFalse(found.present)
        self.assertEqual((found.skills, found.shell_files), ((), ()))

    def test_what_the_real_installer_leaves_is_found_in_every_place(self) -> None:
        self.install("plain")
        found = footprint(self.layout, ZSH, darwin=True)
        self.assertTrue(found.present)
        self.assertTrue(all((found.settings, found.hook, found.shim, found.runtime)))
        self.assertEqual([path.parent.name for path in found.skills], ["agy-bar", "stats", "swap"])
        self.assertEqual(found.shell_files, (self.tmp / ".zshrc",))

    def test_a_single_leftover_is_enough_to_be_found(self) -> None:
        self.install("plain")
        for relative in (".gemini/config/hooks.json", ".local/bin/agy-bar", ".zshrc"):
            (self.tmp / relative).unlink()
        for path in self.layout.skills_dir.rglob("SKILL.md"):
            path.unlink()
        self.layout.settings_file.write_text("{}", encoding="utf-8")
        self.layout.previous_settings_file.unlink()
        found = footprint(self.layout, ZSH, darwin=True)
        self.assertEqual(
            (found.settings, found.hook, found.shim, found.skills, found.shell_files),
            (False, False, False, (), ()),
        )
        self.assertTrue(found.runtime)
        self.assertTrue(found.present)


class SettingsTest(WiringTestCase):
    def test_the_status_line_and_title_agy_bar_set_are_taken_out(self) -> None:
        self.install("plain")
        self.assertEqual(self.cleaned_settings(), {})

    def test_the_users_own_status_line_comes_back_and_their_title_stays(self) -> None:
        self.install("customized")
        self.assertEqual(
            self.cleaned_settings(),
            {
                "model": "gemini-3-pro",
                "statusLine": {"type": "command", "command": "~/bin/my-status", "enabled": True},
                "title": {"type": "command", "command": "~/bin/my-title", "enabled": True},
            },
        )

    def test_an_entry_that_is_not_agy_bars_is_left_alone(self) -> None:
        text = json.dumps({"statusLine": {"command": "~/bin/mine"}, "title": {"command": "x"}})
        self.assertEqual(settings_without_bar(text, None), text)

    def test_the_command_agy_bar_recorded_marks_its_entry_wherever_its_script_is(self) -> None:
        text = json.dumps({"statusLine": {"type": "command", "command": "node /o/bar.js"}})
        previous = {"installedCommand": "node /o/bar.js", "hadStatusLine": False}
        self.assertEqual(json.loads(settings_without_bar(text, previous)), {})

    def test_nothing_is_made_up_when_agy_bar_kept_no_copy_of_the_users_entry(self) -> None:
        self.install("plain")
        found = self.cleaned_settings({"hadStatusLine": True, "hadTitle": True})
        self.assertEqual(found, {})

    def test_text_that_is_no_settings_comes_back_untouched(self) -> None:
        for text in ("", "{broken", "[1]", "null"):
            with self.subTest(text):
                self.assertEqual(settings_without_bar(text, {"installedCommand": "x"}), text)


class HooksTest(WiringTestCase):
    def read(self) -> str:
        return self.layout.hooks_file.read_text(encoding="utf-8")

    def test_a_file_holding_only_agy_bars_hook_is_left_with_nothing(self) -> None:
        self.install("plain")
        self.assertIsNone(hooks_without_bar(self.read()))

    def test_the_hooks_of_the_user_stay(self) -> None:
        self.install("customized")
        kept = hooks_without_bar(self.read())
        assert kept is not None
        self.assertEqual(list(json.loads(kept)), ["my-logger"])

    def test_a_hook_of_the_same_name_that_does_not_run_agy_bar_is_not_removed(self) -> None:
        text = json.dumps({"agy-bar-tui": {"PreInvocation": [{"command": "~/bin/mine"}]}})
        self.assertEqual(hooks_without_bar(text), text)

    def test_text_that_is_no_hooks_file_comes_back_untouched(self) -> None:
        for text in ("", "{broken", "[1]"):
            with self.subTest(text):
                self.assertEqual(hooks_without_bar(text), text)


class FilesTest(WiringTestCase):
    def test_the_skills_agy_bar_wrote_are_told_from_the_users_own_by_its_mark(self) -> None:
        self.install("customized")
        self.assertEqual(
            sorted(path.parent.name for path in bar_skills(self.layout)), ["agy-bar", "swap"]
        )

    def test_the_command_is_agy_bars_only_with_its_mark(self) -> None:
        self.assertFalse(has_bar_shim(self.layout))
        self.layout.shim.parent.mkdir(parents=True)
        self.layout.shim.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
        self.assertFalse(has_bar_shim(self.layout))
        self.install("plain")
        self.assertTrue(has_bar_shim(self.layout))

    def test_the_shell_file_holding_the_block_is_found_for_each_shell(self) -> None:
        for scenario, environ, name in (
            ("plain", ZSH, ".zshrc"),
            ("bash-profile", BASH, ".bash_profile"),
        ):
            with self.subTest(scenario):
                folder = self.tmp / scenario
                unpack(scenario, folder)
                found = shell_files(Layout(folder), environ, darwin=True)
                self.assertEqual(found, (folder / name,))

    def test_the_zsh_file_in_the_home_folder_counts_wherever_zdotdir_now_points(self) -> None:
        self.install("plain")
        elsewhere = {**ZSH, "ZDOTDIR": str(self.tmp / "dots")}
        self.assertEqual(shell_files(self.layout, elsewhere, darwin=True), (self.tmp / ".zshrc",))

    def test_a_shell_file_without_the_block_is_not_listed(self) -> None:
        self.install("custom-agy")
        self.assertEqual(shell_files(self.layout, ZSH, darwin=True), ())
