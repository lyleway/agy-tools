"""What a session's agy last said it does, as LiveQuota keeps it for the tracker."""

from __future__ import annotations

import json
import os
import sys
import unittest

from agylib.hud import Activity
from agylib.live_quota import LiveQuota
from tests.support import FAKE_AGY, recorded_status
from tests.tmpdir import TempDirTestCase


class LiveStatusTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.live_file = self.tmp / "live" / "1.json"
        self.live = LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.live_file,
            user_settings=None,
            cache_path=self.tmp / "quota.json",
            accounts=list,
        )

    def _report(self, name: str, at: float, **changes: object) -> None:
        self.live_file.parent.mkdir(exist_ok=True)
        self.live_file.write_text(json.dumps(recorded_status(name, **changes)), encoding="utf-8")
        os.utime(self.live_file, (at, at))

    def test_there_is_no_status_until_agy_reports_one(self) -> None:
        self.live.sync()
        self.assertIsNone(self.live.status())

    def test_the_newest_report_is_the_status(self) -> None:
        self._report("working", 1_000_000.0)
        self.live.sync()
        status = self.live.status()
        assert status is not None
        self.assertEqual(status.activity, Activity.WORKING)
        self._report("confirm", 1_000_005.0)
        self.live.sync()
        status = self.live.status()
        assert status is not None
        self.assertEqual(status.activity, Activity.CONFIRM)

    def test_a_report_with_no_quota_or_account_is_still_a_status(self) -> None:
        self._report("working", 1_000_000.0, email="", quota={})
        self.live.sync()
        status = self.live.status()
        assert status is not None
        self.assertEqual(status.activity, Activity.WORKING)

    def test_a_report_that_is_no_status_leaves_none(self) -> None:
        self.live_file.parent.mkdir()
        self.live_file.write_text("not json", encoding="utf-8")
        self.live.sync()
        self.assertIsNone(self.live.status())

    @unittest.skipIf(sys.platform == "win32", "Windows has no status line helper")
    def test_the_next_agy_starts_with_no_status_of_the_one_before(self) -> None:
        self._report("confirm", 1_000_000.0)
        self.live.sync()
        self.assertIsNotNone(self.live.status())
        self.live.wrap(FAKE_AGY, [])
        self.assertIsNone(self.live.status())
        self.live.sync()  # the old report is not new news
        self.assertIsNone(self.live.status())
        self._report("idle", 1_000_009.0)
        self.live.sync()
        self.assertIsNotNone(self.live.status())


if __name__ == "__main__":
    unittest.main()
