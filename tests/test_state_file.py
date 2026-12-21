"""The shared state files: never half written, and a job done by one session at a time."""

from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path
from unittest import mock

from agylib._platform import DefaultFileLock
from agylib.state_file import (
    read_object,
    replace_object,
    try_exclusive,
    update_object,
    wait_exclusive,
)
from tests.tmpdir import TempDirTestCase


class ReadObjectTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "state.json"

    def test_an_object_is_read_back(self) -> None:
        self.path.write_text('{"a": 1, "b": ["x"]}', encoding="utf-8")
        self.assertEqual(read_object(self.path), {"a": 1, "b": ["x"]})

    def test_a_missing_file_has_no_object(self) -> None:
        self.assertIsNone(read_object(self.path))

    def test_a_file_that_is_not_json_has_no_object(self) -> None:
        self.path.write_text("{half of a wri", encoding="utf-8")
        self.assertIsNone(read_object(self.path))

    def test_a_file_with_undecodable_bytes_has_no_object(self) -> None:
        self.path.write_bytes(b"\xff\xfe\x00")
        self.assertIsNone(read_object(self.path))

    def test_json_that_is_not_an_object_has_no_object(self) -> None:
        for text in ("[1, 2]", '"text"', "7", "null"):
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                self.assertIsNone(read_object(self.path))

    def test_a_directory_in_the_way_has_no_object(self) -> None:
        self.path.mkdir()
        self.assertIsNone(read_object(self.path))


class ReplaceObjectTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "state" / "state.json"

    def test_the_file_and_its_folder_are_created(self) -> None:
        replace_object(self.path, {"a": 1})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"a": 1})

    def test_the_new_object_replaces_the_old_one_whole(self) -> None:
        replace_object(self.path, {"a": 1, "b": 2})
        replace_object(self.path, {"c": 3})
        self.assertEqual(read_object(self.path), {"c": 3})

    def test_nothing_is_left_beside_the_file(self) -> None:
        replace_object(self.path, {"a": 1})
        self.assertEqual([entry.name for entry in self.path.parent.iterdir()], ["state.json"])

    def test_a_write_that_fails_leaves_the_old_object_and_no_stray_file(self) -> None:
        replace_object(self.path, {"a": 1})
        with (
            mock.patch.object(Path, "replace", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            replace_object(self.path, {"a": 2})
        self.assertEqual(read_object(self.path), {"a": 1})
        self.assertEqual([entry.name for entry in self.path.parent.iterdir()], ["state.json"])

    def test_a_failure_to_stage_the_file_is_raised(self) -> None:
        with (
            mock.patch.object(Path, "write_text", side_effect=OSError("read-only")),
            self.assertRaises(OSError),
        ):
            replace_object(self.path, {"a": 1})
        self.assertFalse(self.path.exists())


class UpdateObjectTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "state" / "state.json"

    @staticmethod
    def add_one(stored: dict[str, object]) -> dict[str, object]:
        count = stored.get("n", 0)
        assert isinstance(count, int)
        return {**stored, "n": count + 1}

    def test_the_change_is_made_to_what_the_file_holds_now(self) -> None:
        replace_object(self.path, {"n": 4, "keep": "me"})
        self.assertTrue(update_object(self.path, self.add_one, 5.0))
        self.assertEqual(read_object(self.path), {"n": 5, "keep": "me"})

    def test_a_file_that_is_not_there_yet_is_changed_from_an_empty_object(self) -> None:
        self.assertTrue(update_object(self.path, self.add_one, 5.0))
        self.assertEqual(read_object(self.path), {"n": 1})

    def test_a_file_that_is_no_object_is_changed_from_an_empty_object(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text("[1, 2]", encoding="utf-8")
        self.assertTrue(update_object(self.path, self.add_one, 5.0))
        self.assertEqual(read_object(self.path), {"n": 1})

    def test_changes_made_at_the_same_time_are_all_applied(self) -> None:
        editors = [
            threading.Thread(target=update_object, args=(self.path, self.add_one, 5.0))
            for _ in range(12)
        ]
        for editor in editors:
            editor.start()
        for editor in editors:
            editor.join()
        self.assertEqual(read_object(self.path), {"n": 12})

    def test_a_file_another_editor_holds_is_left_alone_after_the_wait(self) -> None:
        replace_object(self.path, {"n": 1})
        with (
            wait_exclusive(self.path.with_suffix(".lock"), 5.0),
            mock.patch("agylib.state_file.time.sleep"),
        ):
            self.assertFalse(update_object(self.path, self.add_one, 0.0))
        self.assertEqual(read_object(self.path), {"n": 1})

    def test_a_change_that_fails_leaves_the_file_and_frees_it_for_the_next_editor(self) -> None:
        replace_object(self.path, {"n": 1})

        def refuse(_stored: dict[str, object]) -> dict[str, object]:
            raise ValueError("no")

        with self.assertRaises(ValueError):
            update_object(self.path, refuse, 5.0)
        self.assertEqual(read_object(self.path), {"n": 1})
        self.assertTrue(update_object(self.path, self.add_one, 5.0))

    def test_a_write_that_fails_is_raised(self) -> None:
        with (
            mock.patch.object(Path, "write_text", side_effect=OSError("read-only")),
            self.assertRaises(OSError),
        ):
            update_object(self.path, self.add_one, 5.0)


class TryExclusiveTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.lock_file = self.tmp / "state" / "job.lock"

    def test_a_process_alone_gets_the_job(self) -> None:
        with try_exclusive(self.lock_file) as alone:
            self.assertTrue(alone)

    def test_a_second_taker_is_turned_away_while_the_first_holds_it(self) -> None:
        with try_exclusive(self.lock_file) as first:
            self.assertTrue(first)
            with try_exclusive(self.lock_file) as second:
                self.assertFalse(second)

    def test_a_turned_away_taker_does_not_take_the_job_from_the_holder(self) -> None:
        with try_exclusive(self.lock_file):
            with try_exclusive(self.lock_file):
                pass
            with try_exclusive(self.lock_file) as third:
                self.assertFalse(third)

    def test_the_job_is_free_again_once_the_holder_is_done(self) -> None:
        with try_exclusive(self.lock_file):
            pass
        with try_exclusive(self.lock_file) as again:
            self.assertTrue(again)

    def test_the_job_is_free_again_when_the_holder_fails(self) -> None:
        with self.assertRaises(RuntimeError), try_exclusive(self.lock_file):
            raise RuntimeError("the job broke")
        with try_exclusive(self.lock_file) as again:
            self.assertTrue(again)

    def test_a_lock_held_by_another_handle_turns_the_taker_away(self) -> None:
        self.lock_file.parent.mkdir(parents=True)
        lock = DefaultFileLock()
        with self.lock_file.open("a") as other:
            self.assertTrue(lock.try_lock(other, exclusive=True))
            with try_exclusive(self.lock_file) as alone:
                self.assertFalse(alone)
            lock.unlock(other)


class WaitExclusiveTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.lock_file = self.tmp / "state" / "job.lock"

    def test_a_free_lock_is_taken_at_once(self) -> None:
        with wait_exclusive(self.lock_file, 5.0) as alone:
            self.assertTrue(alone)

    def test_a_lock_that_stays_held_is_given_up_after_the_wait(self) -> None:
        with (
            try_exclusive(self.lock_file),
            mock.patch("agylib.state_file.time.sleep") as slept,
            mock.patch("agylib.state_file.time.monotonic", side_effect=[0.0, 0.0, 6.0]),
            wait_exclusive(self.lock_file, 5.0) as alone,
        ):
            self.assertFalse(alone)
        slept.assert_called_once()

    def test_a_lock_released_meanwhile_is_taken(self) -> None:
        holding, release = threading.Event(), threading.Event()

        def hold() -> None:
            with try_exclusive(self.lock_file):
                holding.set()
                release.wait(5.0)

        holder = threading.Thread(target=hold)
        holder.start()
        self.addCleanup(holder.join)
        self.assertTrue(holding.wait(5.0))
        threading.Timer(0.1, release.set).start()
        with wait_exclusive(self.lock_file, 5.0) as alone:
            self.assertTrue(alone)

    def test_the_lock_is_free_again_afterwards(self) -> None:
        with wait_exclusive(self.lock_file, 5.0):
            pass
        with try_exclusive(self.lock_file) as again:
            self.assertTrue(again)


if __name__ == "__main__":
    unittest.main()
