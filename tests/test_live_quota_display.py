"""The HUD and the title in a session's `--settings`: shown unless the user switched them off,
and never at the cost of the session's quota reports."""

from __future__ import annotations

import json
import shlex
import sys
import unittest
from collections.abc import Callable
from pathlib import Path

from agylib import hud
from agylib.display_switch import set_enabled
from agylib.live_quota import LiveQuota, for_session
from tests.support import FAKE_AGY
from tests.tmpdir import TempDirTestCase

POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the HUD is for POSIX terminals")


def _settings(live: LiveQuota) -> dict[str, dict[str, str]]:
    """The `--settings` agy is started with."""
    settings: dict[str, dict[str, str]] = json.loads(live.wrap(FAKE_AGY, [])[1])
    return settings


def _words(live: LiveQuota) -> list[str]:
    """The words of the status line command agy is started with."""
    return shlex.split(_settings(live)["statusLine"]["command"])


@POSIX_ONLY
class WrapHudTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.hud = self.tmp / "bin" / "agy-hud.py"

    def _live(
        self,
        hud: Callable[[], Path | None],
        title: Callable[[], Path | None] = lambda: None,
        user_settings: Path | None = None,
        *,
        quota_shown: bool = False,
    ) -> LiveQuota:
        return LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.tmp / "live" / "1.json",
            user_settings=user_settings,
            cache_path=self.tmp / "quota.json",
            accounts=list,
            quota_shown=quota_shown,
            hud=hud,
            title=title,
        )

    def test_the_hud_is_put_in_place_and_named_to_the_helper(self) -> None:
        words = _words(self._live(lambda: self.hud))
        self.assertTrue(self.hud.is_file())
        self.assertEqual(shlex.split(words[2])[-1], str(self.hud))

    def test_the_hud_leaves_out_a_quota_the_caller_shows(self) -> None:
        words = _words(self._live(lambda: self.hud, quota_shown=True))
        self.assertEqual(shlex.split(words[2])[-2:], [str(self.hud), "quota,reset"])

    def test_without_a_hud_the_helper_has_nothing_to_show(self) -> None:
        self.assertEqual(len(_words(self._live(lambda: None))), 2)
        self.assertFalse(self.hud.exists())

    def test_a_session_has_no_hud_unless_it_is_given_one(self) -> None:
        live = LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.tmp / "live" / "1.json",
            user_settings=None,
            cache_path=self.tmp / "quota.json",
            accounts=list,
        )
        self.assertEqual(len(_words(live)), 2)

    def test_the_choice_is_made_again_each_time_agy_starts(self) -> None:
        choice: list[Path | None] = [self.hud]
        live = self._live(lambda: choice[0])
        self.assertEqual(len(_words(live)), 3)
        choice[0] = None
        self.assertEqual(len(_words(live)), 2)

    def test_a_hud_that_cannot_be_written_costs_the_session_only_the_hud(self) -> None:
        (self.tmp / "file").write_text("", encoding="utf-8")
        live = self._live(lambda: self.tmp / "file" / "agy-hud.py")
        # The helper is still in front: the quota reports keep arriving.
        self.assertEqual(
            _words(live), [str(self.tmp / "bin" / "helper"), str(self.tmp / "live" / "1.json")]
        )

    def test_the_title_is_worded_by_the_program_it_names(self) -> None:
        settings = _settings(self._live(lambda: None, lambda: self.hud))
        self.assertTrue(self.hud.is_file())
        title = settings["title"]
        self.assertEqual(title["type"], "command")
        self.assertEqual(
            shlex.split(title["command"]),
            ["exec", sys.executable, "-I", "-S", str(self.hud), hud.TAB_FLAG],
        )
        self.assertEqual(len(shlex.split(settings["statusLine"]["command"])), 2)

    def test_a_session_has_no_title_unless_it_is_given_one(self) -> None:
        self.assertNotIn("title", _settings(self._live(lambda: self.hud)))

    def test_a_title_command_of_the_users_stays_in_charge(self) -> None:
        user = self.tmp / "settings.json"
        for own in ({"command": "echo mine"}, {"command": "echo", "enabled": False}):
            user.write_text(json.dumps({"title": own}), encoding="utf-8")
            live = self._live(lambda: self.hud, lambda: self.hud, user)
            self.assertNotIn("title", _settings(live), own)
        self.assertEqual(len(_words(live)), 3)  # the HUD is none of the title's business

    def test_a_title_program_that_cannot_be_written_costs_the_session_only_the_title(self) -> None:
        (self.tmp / "file").write_text("", encoding="utf-8")
        settings = _settings(self._live(lambda: self.hud, lambda: self.tmp / "file" / "agy-hud.py"))
        self.assertEqual(list(settings), ["statusLine"])
        self.assertEqual(len(shlex.split(settings["statusLine"]["command"])), 3)


@POSIX_ONLY
class ForSessionDisplayTest(TempDirTestCase):
    def _live(self, *, title: bool = True, quota_shown: bool = False) -> LiveQuota:
        live = for_session(
            None,
            list,
            self.tmp / "quota.json",
            live_dir=self.tmp / "live",
            helper=self.tmp / "helper",
            hud_bin=self.tmp / "agy-hud.py",
            hud_file=self.tmp / "hud.json",
            title_file=self.tmp / "title.json" if title else None,
            quota_shown=quota_shown,
        )
        assert live is not None
        return live

    def test_a_session_shows_the_hud_unless_the_user_switched_it_off(self) -> None:
        live = self._live()
        self.assertEqual(len(_words(live)), 3)  # nothing chosen yet
        set_enabled(self.tmp / "hud.json", False)
        self.assertEqual(len(_words(live)), 2)
        set_enabled(self.tmp / "hud.json", True)
        self.assertEqual(len(_words(live)), 3)

    def test_a_session_can_have_its_quota_shown_by_its_caller(self) -> None:
        words = _words(self._live(quota_shown=True))
        self.assertEqual(shlex.split(words[2])[-2:], [str(self.tmp / "agy-hud.py"), "quota,reset"])
        set_enabled(self.tmp / "hud.json", False)
        self.assertEqual(len(_words(self._live(quota_shown=True))), 2)  # no HUD, nothing to tell

    def test_a_session_sets_the_title_unless_the_user_switched_it_off(self) -> None:
        live = self._live()
        self.assertIn("title", _settings(live))  # nothing chosen yet
        set_enabled(self.tmp / "title.json", False)
        self.assertNotIn("title", _settings(live))
        set_enabled(self.tmp / "title.json", True)
        self.assertIn("title", _settings(live))

    def test_a_session_without_a_title_file_never_sets_the_title(self) -> None:
        self.assertNotIn("title", _settings(self._live(title=False)))


if __name__ == "__main__":
    unittest.main()
