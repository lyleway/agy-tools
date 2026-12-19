"""The record of a migration: found by comparing, and undone only where nothing changed since."""

from __future__ import annotations

import json
import shutil
import stat
import sys
import unittest
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from agylib.accounts import AccountStore
from agylib.errors import UserFacingError
from agylib.migrate_journal import Undone, Watch, new_stamp, recording, undo, undoable
from tests.support import FileKeychain, make_token
from tests.tmpdir import TempDirTestCase

NOON = datetime(2026, 12, 19, 12, 0, 0)
POSIX_MODES = unittest.skipIf(sys.platform == "win32", "Windows has no file mode bits")
SYMLINKS = unittest.skipIf(sys.platform == "win32", "symbolic links need privileges on Windows")


def writing(path: Path, text: str) -> Callable[[], None]:
    def change() -> None:
        path.write_text(text, encoding="utf-8")

    return change


class JournalTestCase(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.root = self.tmp / "records"
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.keychain = FileKeychain(self.tmp / "keychain.json")
        self.store = AccountStore(self.keychain, self.tmp / "slot.lock")

    def migrate(self, watch: Watch, change: Callable[[], None], stamp: str = "one") -> None:
        with recording(self.root, watch, stamp):
            change()

    def undo(self, stamp: str | None = None) -> Undone:
        return undo(self.root, stamp, self.store)

    def put(self, name: str, text: str, mode: int = 0o644) -> Path:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path


class FilesTest(JournalTestCase):
    @POSIX_MODES
    def test_a_changed_file_comes_back_byte_for_byte_with_its_mode(self) -> None:
        path = self.put("a.txt", "before\n", 0o640)

        def change() -> None:
            path.write_text("after\n", encoding="utf-8")
            path.chmod(0o600)

        self.migrate(Watch(files=(path,)), change)
        undone = self.undo()
        self.assertEqual(path.read_text(encoding="utf-8"), "before\n")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        self.assertEqual((undone.restored, undone.kept), (1, ()))

    def test_a_deleted_file_comes_back(self) -> None:
        path = self.put("a.txt", "kept\n")
        self.migrate(Watch(files=(path,)), path.unlink)
        self.undo()
        self.assertEqual(path.read_text(encoding="utf-8"), "kept\n")

    def test_a_file_the_migration_made_goes_with_the_folders_it_made(self) -> None:
        path = self.work / "new" / "deeper" / "a.txt"

        def change() -> None:
            path.parent.mkdir(parents=True)
            path.write_text("x", encoding="utf-8")

        self.migrate(Watch(files=(path,)), change)
        self.undo()
        self.assertFalse((self.work / "new").exists())
        self.assertTrue(self.work.is_dir())

    def test_a_folder_that_was_there_stays(self) -> None:
        self.put("old/keep.txt", "k")
        path = self.work / "old" / "a.txt"
        self.migrate(Watch(files=(path,)), writing(path, "x"))
        self.undo()
        self.assertEqual(sorted(p.name for p in (self.work / "old").iterdir()), ["keep.txt"])

    def test_a_folder_that_is_not_empty_is_never_removed(self) -> None:
        path = self.work / "new" / "a.txt"

        def change() -> None:
            path.parent.mkdir()
            path.write_text("x", encoding="utf-8")
            (path.parent / "theirs.txt").write_text("not ours", encoding="utf-8")

        self.migrate(Watch(files=(path,)), change)
        self.undo()
        self.assertEqual([p.name for p in (self.work / "new").iterdir()], ["theirs.txt"])

    @SYMLINKS
    def test_links_are_recorded_by_where_they_point(self) -> None:
        made, moved, removed = (self.work / name for name in ("made", "moved", "removed"))
        moved.symlink_to("one")
        removed.symlink_to("two")

        def change() -> None:
            made.symlink_to("three")
            moved.unlink()
            moved.symlink_to("four")
            removed.unlink()

        self.migrate(Watch(files=(made, moved, removed)), change)
        self.undo()
        self.assertFalse(made.is_symlink())
        self.assertEqual(moved.readlink(), Path("one"))
        self.assertEqual(removed.readlink(), Path("two"))


class WatchTest(JournalTestCase):
    def test_every_file_under_a_watched_folder_is_recorded(self) -> None:
        kept = self.put("tree/keep.txt", "k")
        edited = self.put("tree/sub/edit.txt", "e")
        deleted = self.put("tree/sub/gone.txt", "g")

        def change() -> None:
            edited.write_text("changed", encoding="utf-8")
            deleted.unlink()
            (self.work / "tree" / "sub" / "new.txt").write_text("n", encoding="utf-8")

        self.migrate(Watch(trees=(self.work / "tree",)), change)
        self.assertEqual(self.undo().restored, 3)
        self.assertEqual(kept.read_text(encoding="utf-8"), "k")
        self.assertEqual(edited.read_text(encoding="utf-8"), "e")
        self.assertEqual(deleted.read_text(encoding="utf-8"), "g")
        self.assertFalse((self.work / "tree" / "sub" / "new.txt").exists())

    def test_a_folder_the_migration_made_in_a_watched_one_goes_with_it(self) -> None:
        tree = self.work / "tree"

        def change() -> None:
            (tree / "a").mkdir(parents=True)
            (tree / "a" / "f.txt").write_text("x", encoding="utf-8")

        self.migrate(Watch(trees=(tree,)), change)
        self.undo()
        self.assertFalse(tree.exists())

    def test_a_whole_folder_taken_away_comes_back(self) -> None:
        self.put("tree/a/f.txt", "1")
        self.put("tree/g.txt", "2")
        self.migrate(Watch(trees=(self.work / "tree",)), lambda: shutil.rmtree(self.work / "tree"))
        self.undo()
        self.assertEqual((self.work / "tree" / "a" / "f.txt").read_text(encoding="utf-8"), "1")
        self.assertEqual((self.work / "tree" / "g.txt").read_text(encoding="utf-8"), "2")

    def test_a_file_that_appears_among_those_a_pattern_looks_for_is_recorded(self) -> None:
        mine = self.put("agy-old", "o")
        other = self.put("unrelated", "u")
        created = self.work / "agy-new"

        def change() -> None:
            created.write_text("n", encoding="utf-8")
            mine.unlink()
            other.unlink()

        self.migrate(Watch(patterns=((self.work, "agy-*"),)), change)
        self.undo()
        self.assertFalse(created.exists())
        self.assertTrue(mine.exists())
        self.assertFalse(other.exists())


class RecordTest(JournalTestCase):
    def test_a_migration_that_changed_nothing_leaves_no_record(self) -> None:
        path = self.put("a.txt", "same")
        self.migrate(Watch(files=(path,)), writing(path, "same"))
        self.assertFalse((self.root / "one").exists())
        with self.assertRaises(UserFacingError) as caught:
            self.undo()
        self.assertIn("没有可以撤销", str(caught.exception))

    def test_what_the_user_changed_since_stays_and_is_listed(self) -> None:
        theirs, ours = self.put("theirs.txt", "1"), self.put("ours.txt", "1")

        def change() -> None:
            theirs.write_text("2", encoding="utf-8")
            ours.write_text("2", encoding="utf-8")

        self.migrate(Watch(files=(theirs, ours)), change)
        theirs.write_text("their own edit", encoding="utf-8")
        undone = self.undo()
        self.assertEqual(theirs.read_text(encoding="utf-8"), "their own edit")
        self.assertEqual(ours.read_text(encoding="utf-8"), "1")
        self.assertEqual((undone.restored, undone.kept), (1, (str(theirs),)))

    def test_a_file_the_user_deleted_since_is_not_brought_back(self) -> None:
        path = self.put("a.txt", "1")
        self.migrate(Watch(files=(path,)), writing(path, "2"))
        path.unlink()
        self.assertEqual(self.undo().kept, (str(path),))
        self.assertFalse(path.exists())

    def test_a_migration_that_fails_part_way_is_recorded_and_can_be_undone(self) -> None:
        path = self.put("a.txt", "1")

        def change() -> None:
            path.write_text("2", encoding="utf-8")
            raise OSError("disk full")

        with self.assertRaises(OSError):
            self.migrate(Watch(files=(path,)), change)
        manifest = json.loads((self.root / "one" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "failed")
        self.undo()
        self.assertEqual(path.read_text(encoding="utf-8"), "1")

    def test_a_migration_is_undone_once(self) -> None:
        path = self.put("a.txt", "1")
        self.migrate(Watch(files=(path,)), writing(path, "2"))
        self.undo()
        with self.assertRaises(UserFacingError) as caught:
            self.undo("one")
        self.assertIn("已经撤销过", str(caught.exception))

    def test_the_latest_one_still_standing_is_undone_by_default(self) -> None:
        path = self.put("a.txt", "0")
        for stamp, text in (("20261201-000000", "1"), ("20261202-000000", "2")):
            self.migrate(
                Watch(files=(path,)),
                writing(path, text),
                stamp,
            )
        self.undo()
        self.assertEqual(path.read_text(encoding="utf-8"), "1")
        self.undo()
        self.assertEqual(path.read_text(encoding="utf-8"), "0")

    def test_one_can_be_named(self) -> None:
        a, b = self.put("a.txt", "a0"), self.put("b.txt", "b0")
        self.migrate(Watch(files=(a,)), writing(a, "a1"), "first")
        self.migrate(Watch(files=(b,)), writing(b, "b1"), "second")
        self.undo("first")
        self.assertEqual(
            (a.read_text(encoding="utf-8"), b.read_text(encoding="utf-8")), ("a0", "b1")
        )

    def test_a_name_that_does_not_exist_or_is_a_path_finds_nothing(self) -> None:
        path = self.put("a.txt", "1")
        self.migrate(Watch(files=(path,)), writing(path, "2"))
        for name in ("nope", "../records/one", "one/../one", "/tmp"):
            with self.subTest(name), self.assertRaises(UserFacingError) as caught:
                self.undo(name)
            self.assertIn("找不到", str(caught.exception))

    @POSIX_MODES
    def test_the_record_is_for_its_owner_only(self) -> None:
        path = self.put("a.txt", "secret")
        self.migrate(Watch(files=(path,)), writing(path, "2"))
        folder = self.root / "one"
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((folder / "files").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((folder / "manifest.json").stat().st_mode), 0o600)
        for copy in (folder / "files").iterdir():
            self.assertEqual(stat.S_IMODE(copy.stat().st_mode), 0o600)


class UndoableTest(JournalTestCase):
    def test_the_migration_that_can_be_undone_is_named_until_it_is_undone(self) -> None:
        path = self.put("a.txt", "x")
        self.assertEqual(undoable(self.root), "")
        self.migrate(Watch(files=(path,)), writing(path, "y"), stamp="one")
        self.migrate(Watch(files=(path,)), writing(path, "z"), stamp="two")
        self.assertEqual(undoable(self.root), "two")
        self.undo()
        self.assertEqual(undoable(self.root), "one")
        self.undo()
        self.assertEqual(undoable(self.root), "")


class StampTest(JournalTestCase):
    def test_a_name_follows_the_time(self) -> None:
        self.assertEqual(new_stamp(self.root, NOON), "20261219-120000")

    def test_two_migrations_in_one_second_do_not_share_a_name(self) -> None:
        for expected in ("20261219-120000", "20261219-120000-2", "20261219-120000-3"):
            stamp = new_stamp(self.root, NOON)
            self.assertEqual(stamp, expected)
            (self.root / stamp).mkdir(parents=True)


class LoginsTest(JournalTestCase):
    def write_login(self, email: str, access: str) -> str:
        self.store.write_backup(email, make_token(email, access=access))
        stored = self.store.backup_raw(email)
        assert stored is not None
        return stored

    def test_the_logins_a_migration_wrote_go_unless_they_were_refreshed_since(self) -> None:
        def change() -> None:
            for email in ("a@x.com", "b@x.com", "c@x.com"):
                journal.keep_login(email, self.write_login(email, "first"))

        with recording(self.root, Watch(), "one") as journal:
            change()
        self.write_login("b@x.com", "second")
        self.store.delete_backup("c@x.com")
        undone = self.undo()
        self.assertEqual((undone.logins_removed, undone.logins_kept), (1, 1))
        self.assertIsNone(self.store.backup_raw("a@x.com"))
        self.assertIsNotNone(self.store.backup_raw("b@x.com"))

    def test_a_migration_that_only_added_logins_still_has_a_record(self) -> None:
        with recording(self.root, Watch(), "one") as journal:
            journal.keep_login("a@x.com", self.write_login("a@x.com", "first"))
        self.assertEqual(self.undo().logins_removed, 1)
