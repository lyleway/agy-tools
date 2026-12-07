"""Rotation groups: who an account may hand a session to, and how that is kept."""

from __future__ import annotations

import contextlib
import json
import threading
import time
import unittest
from collections.abc import Iterator, Mapping
from pathlib import Path
from unittest import mock

from agylib import rotation_groups
from agylib.accounts import load_accounts
from agylib.errors import UserFacingError
from agylib.rotation_groups import (
    MAX_NAME_LENGTH,
    GroupError,
    Peers,
    RotationGroups,
    assign,
    forget,
    load_rotation_groups,
)
from agylib.state_file import try_exclusive
from tests.support import ACCOUNTS
from tests.tmpdir import TempDirTestCase

A, B, C = ACCOUNTS


class GroupsTestCase(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.accounts = self.tmp / "accounts.txt"
        self.groups = self.tmp / "agy-rotation-groups.json"
        self.old_list = self.tmp / "agy-manual-only.txt"
        self.accounts.write_text("".join(f"{email}\n" for email in ACCOUNTS), encoding="utf-8")

    def write_groups(self, content: object) -> None:
        self.groups.write_text(json.dumps(content), encoding="utf-8")

    def stored(self) -> object:
        return json.loads(self.groups.read_text(encoding="utf-8"))

    def load(self) -> RotationGroups:
        return load_rotation_groups(self.accounts, self.groups)

    def assign(self, email: str, group: str) -> str | None:
        return assign(email, group, self.accounts, self.groups)


class LoadTest(GroupsTestCase):
    def test_accounts_are_grouped_in_roster_order(self) -> None:
        self.write_groups({C: "个人", B: "Pro", A: "Pro"})
        groups = self.load()
        self.assertEqual(dict(groups.members), {"Pro": (A, B), "个人": (C,)})
        self.assertEqual(groups.ungrouped, ())

    def test_a_listed_account_in_no_group_is_ungrouped(self) -> None:
        self.write_groups({A: "Pro"})
        groups = self.load()
        self.assertEqual((dict(groups.members), groups.ungrouped), ({"Pro": (A,)}, (B, C)))
        self.assertIsNone(groups.group_of(B))

    def test_an_account_no_longer_listed_is_ignored(self) -> None:
        self.write_groups({A: "Pro", "gone@x.com": "Pro"})
        self.assertEqual(dict(self.load().members), {"Pro": (A,)})

    def test_entries_that_are_not_a_name_are_ignored(self) -> None:
        self.write_groups({A: 5, B: "", C: "Pro"})
        groups = self.load()
        self.assertEqual((dict(groups.members), groups.ungrouped), ({"Pro": (C,)}, (A, B)))

    def test_a_session_may_move_to_the_other_accounts_of_its_own_group_only(self) -> None:
        self.write_groups({A: "Pro", B: "Pro", C: "Free"})
        groups = self.load()
        self.assertEqual(groups.peers(A), Peers("Pro", (B,)))
        self.assertEqual(groups.peers(C), Peers("Free", ()))
        self.assertEqual(groups.peers("nobody@x.com"), Peers(None, ()))

    def test_something_to_rotate_between_needs_two_accounts_in_one_group(self) -> None:
        self.write_groups({A: "Pro", B: "Free", C: "Solo"})
        self.assertFalse(self.load().rotates())
        self.write_groups({A: "Pro", B: "Pro"})
        self.assertTrue(self.load().rotates())

    def test_a_damaged_file_means_no_groups_and_is_left_as_it_is(self) -> None:
        self.groups.write_text("{not json", encoding="utf-8")
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        groups = self.load()
        self.assertEqual((dict(groups.members), groups.ungrouped), ({}, tuple(ACCOUNTS)))
        self.assertEqual(self.groups.read_text(encoding="utf-8"), "{not json")
        self.assertTrue(self.old_list.exists())


class TakeOverTest(GroupsTestCase):
    """The first read turns the manual-only list into groups."""

    def test_every_account_the_old_list_did_not_leave_out_joins_one_group(self) -> None:
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        groups = self.load()
        self.assertEqual((dict(groups.members), groups.ungrouped), ({"默认": (A, C)}, (B,)))
        self.assertEqual(self.stored(), {A: "默认", C: "默认"})

    def test_the_old_list_is_removed_once_the_groups_are_written(self) -> None:
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        self.load()
        self.assertFalse(self.old_list.exists())

    def test_without_an_old_list_every_account_joins_the_group(self) -> None:
        self.assertEqual(dict(self.load().members), {"默认": tuple(ACCOUNTS)})

    def test_a_new_install_starts_with_nobody_grouped(self) -> None:
        self.accounts.unlink()
        self.assertEqual(dict(self.load().members), {})
        self.assertEqual(self.stored(), {})
        # Accounts added later are not carried over: that happened once, at the first read.
        self.accounts.write_text(f"{A}\n", encoding="utf-8")
        groups = self.load()
        self.assertEqual((dict(groups.members), groups.ungrouped), ({}, (A,)))

    def test_it_happens_once(self) -> None:
        self.load()
        self.old_list.write_text(f"{A}\n", encoding="utf-8")
        self.assertEqual(dict(self.load().members), {"默认": tuple(ACCOUNTS)})
        self.assertTrue(self.old_list.exists())

    def test_the_old_list_stays_while_the_groups_cannot_be_written(self) -> None:
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        with mock.patch("agylib.rotation_groups.replace_object", side_effect=OSError("read-only")):
            groups = self.load()
        self.assertEqual(dict(groups.members), {"默认": (A, C)})
        self.assertTrue(self.old_list.exists())
        self.assertFalse(self.groups.exists())

    def test_the_first_edit_carries_the_old_list_over_too(self) -> None:
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        self.assertEqual(self.assign(A, "Pro"), "Pro")
        self.assertEqual(self.stored(), {A: "Pro", C: "默认"})

    def test_a_directory_that_cannot_be_written_still_gives_the_old_answer(self) -> None:
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        denied = PermissionError("read-only")
        with mock.patch("agylib.rotation_groups.try_exclusive", side_effect=denied):
            groups = self.load()
        self.assertEqual(dict(groups.members), {"默认": (A, C)})
        self.assertTrue(self.old_list.exists())
        self.assertFalse(self.groups.exists())

    def test_a_second_reader_starting_meanwhile_gets_the_same_answer_and_changes_nothing(
        self,
    ) -> None:
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        started: list[bool] = []
        meanwhile: list[RotationGroups] = []

        def second_reader(path: Path) -> list[str]:
            # The first reader is about to read the old list when another one starts.
            if path == self.old_list and not started:
                started.append(True)
                meanwhile.append(self.load())
            return load_accounts(path)

        with (
            mock.patch("agylib.rotation_groups.load_accounts", second_reader),
            mock.patch("agylib.rotation_groups._EDIT_WAIT_SECONDS", 0.05),
        ):
            first = self.load()
        for groups in (first, *meanwhile):
            self.assertEqual((dict(groups.members), groups.ungrouped), ({"默认": (A, C)}, (B,)))
        self.assertEqual(self.stored(), {A: "默认", C: "默认"})

    def test_a_reader_that_waited_for_its_turn_finds_the_takeover_done(self) -> None:
        self.old_list.write_text(f"{B}\n", encoding="utf-8")
        real_editing = rotation_groups._editing
        meanwhile: list[RotationGroups] = []

        @contextlib.contextmanager
        def after_another_reader(groups_file: Path) -> Iterator[None]:
            # Another reader completes the takeover between this one's first look and its turn.
            if not meanwhile:
                with mock.patch("agylib.rotation_groups._editing", real_editing):
                    meanwhile.append(self.load())
            with real_editing(groups_file):
                yield

        with mock.patch("agylib.rotation_groups._editing", after_another_reader):
            groups = self.load()
        self.assertEqual((dict(groups.members), groups.ungrouped), ({"默认": (A, C)}, (B,)))
        self.assertEqual(self.stored(), {A: "默认", C: "默认"})


class AssignTest(GroupsTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_groups({})

    def test_an_account_joins_the_group_it_is_given(self) -> None:
        self.assertEqual(self.assign(A, "Pro"), "Pro")
        self.assertEqual(self.assign(B, "Pro"), "Pro")
        self.assertEqual(self.load().peers(A), Peers("Pro", (B,)))

    def test_moving_to_another_group_leaves_the_first(self) -> None:
        self.assign(A, "Pro")
        self.assign(A, "Free")
        self.assertEqual(self.stored(), {A: "Free"})

    def test_a_blank_name_takes_the_account_out_of_its_group(self) -> None:
        self.assign(A, "Pro")
        self.assertIsNone(self.assign(A, "   "))
        self.assertEqual(self.stored(), {})
        self.assertIsNone(self.assign(B, ""))

    def test_surrounding_and_repeated_spaces_are_not_part_of_the_name(self) -> None:
        self.assertEqual(self.assign(A, "  工作   小组 "), "工作 小组")

    def test_a_name_spelled_like_an_existing_group_ignoring_case_joins_it(self) -> None:
        self.assign(A, "Pro")
        self.assertEqual(self.assign(B, "pRO"), "Pro")
        self.assertEqual(dict(self.load().members), {"Pro": (A, B)})

    def test_the_longest_name_is_accepted_and_a_longer_one_is_not(self) -> None:
        longest = "长" * MAX_NAME_LENGTH
        self.assertEqual(self.assign(A, longest), longest)
        with self.assertRaises(GroupError) as raised:
            self.assign(B, longest + "长")
        self.assertIn(str(MAX_NAME_LENGTH), str(raised.exception))
        self.assertEqual(self.stored(), {A: longest})

    def test_a_name_with_control_characters_is_refused_and_nothing_is_saved(self) -> None:
        for name in ("a\x00b", "a\x1b[31m", "a\u200db"):
            with self.subTest(name=name), self.assertRaises(GroupError):
                self.assign(A, name)
        self.assertEqual(self.stored(), {})

    def test_symbols_and_emoji_are_fine_in_a_name(self) -> None:
        self.assertEqual(self.assign(A, "🔥 pro-2"), "🔥 pro-2")

    def test_a_group_that_cannot_be_saved_is_reported_in_plain_words(self) -> None:
        with (
            mock.patch("agylib.rotation_groups.replace_object", side_effect=OSError("disk full")),
            self.assertRaises(GroupError) as raised,
        ):
            self.assign(A, "Pro")
        self.assertIsInstance(raised.exception, UserFacingError)
        self.assertNotIn("disk full", str(raised.exception))
        self.assertEqual(raised.exception.detail, "disk full")


class EditsTakeTurnsTest(GroupsTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_groups({})

    def test_two_edits_at_once_both_end_up_saved(self) -> None:
        saving = threading.Event()
        calls: list[Path] = []
        save = rotation_groups._save

        def slow_save(groups_file: Path, assigned: Mapping[str, str]) -> None:
            # The first edit has read the file and holds its change back while the second tries.
            if not calls:
                calls.append(groups_file)
                saving.set()
                time.sleep(0.3)
            save(groups_file, assigned)

        with mock.patch("agylib.rotation_groups._save", slow_save):
            first = threading.Thread(target=self.assign, args=(A, "Pro"))
            first.start()
            self.assertTrue(saving.wait(5))
            self.assign(B, "Free")
            first.join()
        self.assertEqual(self.stored(), {A: "Pro", B: "Free"})

    def test_an_edit_that_cannot_reach_the_lock_is_reported_in_plain_words(self) -> None:
        denied = PermissionError("read-only")
        with (
            mock.patch("agylib.rotation_groups.try_exclusive", side_effect=denied),
            self.assertRaises(GroupError) as raised,
        ):
            self.assign(A, "Pro")
        self.assertIsInstance(raised.exception, UserFacingError)
        self.assertNotIn("read-only", str(raised.exception))
        self.assertEqual(raised.exception.detail, str(denied))
        self.assertEqual(self.stored(), {})

    def test_an_edit_gives_up_in_plain_words_when_another_one_does_not_end(self) -> None:
        with (
            try_exclusive(self.groups.with_suffix(".lock")) as held,
            mock.patch("agylib.rotation_groups._EDIT_WAIT_SECONDS", 0.05),
            self.assertRaises(GroupError),
        ):
            self.assertTrue(held)
            self.assign(A, "Pro")
        self.assertEqual(self.stored(), {})


class ForgetTest(GroupsTestCase):
    def test_forgetting_an_account_takes_out_only_that_account(self) -> None:
        self.write_groups({A: "Pro", B: "Pro"})
        forget(B, self.accounts, self.groups)
        self.assertEqual(self.stored(), {A: "Pro"})

    def test_forgetting_an_account_in_no_group_leaves_the_file_alone(self) -> None:
        self.write_groups({A: "Pro"})
        with mock.patch("agylib.rotation_groups.replace_object") as write:
            forget(B, self.accounts, self.groups)
        write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
