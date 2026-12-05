"""The record of the agy build the self-test judged last: identifying builds, what is remembered."""

from __future__ import annotations

import os
import unittest

from agylib.build_record import Build, BuildRecord, Result, identify
from tests.tmpdir import TempDirTestCase

BUILD = Build(262_077_584, 1_796_452_688_954_331_452)
OTHER = Build(262_077_584, 1_796_452_688_954_331_453)


class IdentifyTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.agy = self.tmp / "agy"
        self.agy.write_bytes(b"build-1")

    def test_a_build_is_told_by_the_size_and_mtime_of_its_executable(self) -> None:
        stat = self.agy.stat()
        self.assertEqual(identify(self.agy), Build(stat.st_size, stat.st_mtime_ns))

    def test_an_update_changes_the_identity_even_at_the_same_size(self) -> None:
        before = identify(self.agy)
        os.utime(self.agy, ns=(1_000_000_000, 2_000_000_000))
        self.assertNotEqual(identify(self.agy), before)

    def test_a_different_size_is_a_different_build(self) -> None:
        before = identify(self.agy)
        self.agy.write_bytes(b"build-22")
        self.assertNotEqual(identify(self.agy), before)

    def test_a_missing_executable_has_no_identity(self) -> None:
        self.agy.unlink()
        self.assertIsNone(identify(self.agy))


class BuildRecordTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "state" / "build-record.json"
        self.record = BuildRecord(self.path)

    def test_a_build_never_judged_has_no_result(self) -> None:
        self.assertIsNone(self.record.result_of(BUILD))

    def test_each_result_is_remembered(self) -> None:
        results: tuple[Result, ...] = ("passed", "failed")
        for result in results:
            with self.subTest(result=result):
                self.record.save(BUILD, result)
                self.assertEqual(self.record.result_of(BUILD), result)

    def test_the_result_is_there_for_whoever_asks_next(self) -> None:
        self.record.save(BUILD, "failed")
        self.assertEqual(BuildRecord(self.path).result_of(BUILD), "failed")

    def test_another_build_has_no_result(self) -> None:
        self.record.save(BUILD, "passed")
        self.assertIsNone(self.record.result_of(OTHER))

    def test_no_build_has_no_result(self) -> None:
        self.record.save(BUILD, "passed")
        self.assertIsNone(self.record.result_of(None))

    def test_judging_another_build_forgets_the_previous_one(self) -> None:
        self.record.save(BUILD, "failed")
        self.record.save(OTHER, "passed")
        self.assertEqual(self.record.result_of(OTHER), "passed")
        self.assertIsNone(self.record.result_of(BUILD))

    def test_a_later_result_for_the_same_build_replaces_the_earlier_one(self) -> None:
        self.record.save(BUILD, "failed")
        self.record.save(BUILD, "passed")
        self.assertEqual(self.record.result_of(BUILD), "passed")

    def test_a_damaged_record_judges_nothing(self) -> None:
        self.path.parent.mkdir()
        damaged = (
            "{not json",
            "[1]",
            "",
            '{"build": "nope", "result": "passed"}',
            '{"build": [262077584, 1796452688954331452], "result": "unsure"}',
            '{"build": [262077584, 1796452688954331452]}',
            '{"result": "passed"}',
        )
        for content in damaged:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                self.assertIsNone(self.record.result_of(BUILD))

    def test_saving_leaves_no_staging_file_behind(self) -> None:
        self.record.save(BUILD, "passed")
        self.assertEqual([item.name for item in self.path.parent.iterdir()], [self.path.name])

    def test_a_record_that_cannot_be_written_raises_and_leaves_nothing(self) -> None:
        blocked = self.tmp / "occupied"
        blocked.write_text("a file where the folder should be", encoding="utf-8")
        with self.assertRaises(OSError):
            BuildRecord(blocked / "build-record.json").save(BUILD, "passed")
        self.assertEqual(list(self.tmp.iterdir()), [blocked])

    def test_a_staging_file_that_cannot_be_moved_into_place_is_cleaned_up(self) -> None:
        # A folder sits where the record belongs, so the final replace fails after the write.
        self.path.mkdir(parents=True)
        with self.assertRaises(OSError):
            self.record.save(BUILD, "passed")
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
