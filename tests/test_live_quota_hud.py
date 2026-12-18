"""The HUD in a session's `--settings`: shown unless the user switched it off, and never at the
cost of the session's quota reports."""

from __future__ import annotations

import json
import shlex
import sys
import unittest
from collections.abc import Callable
from pathlib import Path

from agylib.hud_setting import set_enabled
from agylib.live_quota import LiveQuota, for_session
from tests.support import FAKE_AGY
from tests.tmpdir import TempDirTestCase

POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the HUD is for POSIX terminals")


def _words(live: LiveQuota) -> list[str]:
    """The words of the status line command agy is started with."""
    settings = json.loads(live.wrap(FAKE_AGY, [])[1])
    return shlex.split(settings["statusLine"]["command"])


@POSIX_ONLY
class WrapHudTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.hud = self.tmp / "bin" / "agy-hud.py"

    def _live(self, hud: Callable[[], Path | None]) -> LiveQuota:
        return LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.tmp / "live" / "1.json",
            user_settings=None,
            cache_path=self.tmp / "quota.json",
            accounts=list,
            hud=hud,
        )

    def test_the_hud_is_put_in_place_and_named_to_the_helper(self) -> None:
        words = _words(self._live(lambda: self.hud))
        self.assertTrue(self.hud.is_file())
        self.assertEqual(shlex.split(words[2])[-1], str(self.hud))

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
        words = _words(self._live(lambda: self.tmp / "file" / "agy-hud.py"))
        # The helper is still in front: the quota reports keep arriving.
        self.assertEqual(
            words, [str(self.tmp / "bin" / "helper"), str(self.tmp / "live" / "1.json")]
        )


@POSIX_ONLY
class ForSessionHudTest(TempDirTestCase):
    def test_a_session_shows_the_hud_unless_the_user_switched_it_off(self) -> None:
        hud_file = self.tmp / "hud.json"
        live = for_session(
            None,
            list,
            self.tmp / "quota.json",
            live_dir=self.tmp / "live",
            helper=self.tmp / "helper",
            hud_bin=self.tmp / "agy-hud.py",
            hud_file=hud_file,
        )
        assert live is not None
        self.assertEqual(len(_words(live)), 3)  # nothing chosen yet
        set_enabled(hud_file, False)
        self.assertEqual(len(_words(live)), 2)
        set_enabled(hud_file, True)
        self.assertEqual(len(_words(live)), 3)


if __name__ == "__main__":
    unittest.main()
