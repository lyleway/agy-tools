"""The quota-observation journal used by the experimental quota estimate."""

from __future__ import annotations

import json
from unittest import mock

from agylib.paths import QUOTA_OBSERVATIONS_FILE
from agylib.quota_observations import Observation, load, observations_path, record
from tests.tmpdir import TempDirTestCase


class ObservationsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "quota-observations.jsonl"

    def test_the_journal_sits_beside_the_cache_or_ledger(self) -> None:
        self.assertEqual(
            observations_path(self.tmp / "quota_cache.json"),
            self.tmp / QUOTA_OBSERVATIONS_FILE.name,
        )

    def test_readings_are_appended_and_loaded_in_time_order(self) -> None:
        record(
            self.path,
            "a@x.com",
            2_000,
            {"g5": (0.77, "2026-12-25T14:36:42Z"), "cw": (1.0, "")},
            exact=True,
        )
        record(self.path, "b@x.com", 1_000, {"gw": (0.94, "2026-12-28T08:53:18Z")}, exact=False)
        self.assertEqual(
            load(self.path),
            (
                Observation(1_000, "b@x.com", "gw", 0.94, "2026-12-28T08:53:18Z", False),
                Observation(2_000, "a@x.com", "cw", 1.0, "", True),
                Observation(2_000, "a@x.com", "g5", 0.77, "2026-12-25T14:36:42Z", True),
            ),
        )

    def test_invalid_values_are_skipped_while_valid_ones_are_kept(self) -> None:
        record(
            self.path,
            "a@x.com",
            1_000,
            {"g5": (1.5, ""), "gw": (-0.1, ""), "unknown": (0.5, "")},
            exact=True,
        )
        self.assertFalse(self.path.exists())
        record(self.path, "", 1_000, {"g5": (0.5, "")}, exact=True)
        record(self.path, "a@x.com", 0, {"g5": (0.5, "")}, exact=True)
        record(self.path, "a@x.com", 1_000, {"g5": (0.5, "r")}, exact=True)
        self.assertEqual(
            load(self.path),
            (Observation(1_000, "a@x.com", "g5", 0.5, "r", True),),
        )

    def test_damaged_lines_and_a_missing_file_read_as_no_observations(self) -> None:
        self.assertEqual(load(self.path), ())
        good = json.dumps(
            {
                "at_ms": 1_000,
                "account": "a@x.com",
                "bucket": "g5",
                "remaining": 0.5,
                "reset": "",
                "exact": True,
            }
        )
        self.path.write_text(
            "\n".join(
                [
                    "not json",
                    "[]",
                    json.dumps(
                        {"at_ms": True, "account": "a@x.com", "bucket": "g5", "remaining": 0.5}
                    ),
                    json.dumps(
                        {"at_ms": 1_000, "account": "a@x.com", "bucket": "bad", "remaining": 0.5}
                    ),
                    json.dumps(
                        {"at_ms": 1_000, "account": "a@x.com", "bucket": "g5", "remaining": "x"}
                    ),
                    json.dumps(
                        {
                            "at_ms": 1_000,
                            "account": "a@x.com",
                            "bucket": "g5",
                            "remaining": 0.5,
                            "exact": 1,
                        }
                    ),
                    good,
                ]
            ),
            encoding="utf-8",
        )
        self.assertEqual(len(load(self.path)), 1)

    def test_an_oversized_journal_keeps_only_the_newest_lines(self) -> None:
        with (
            mock.patch("agylib.quota_observations._MAX_BYTES", 200),
            mock.patch("agylib.quota_observations._KEEP_LINES", 3),
        ):
            for index in range(6):
                record(self.path, "a@x.com", 1_000 + index, {"g5": (0.5, "")}, exact=True)
        loaded = load(self.path)
        self.assertLessEqual(len(loaded), 3)
        self.assertEqual(loaded[-1].at_ms, 1_005)
