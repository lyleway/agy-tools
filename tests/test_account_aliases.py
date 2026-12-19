"""The short names the user gave their accounts."""

from __future__ import annotations

import json
import threading

from agylib.account_aliases import (
    MAX_LENGTH,
    AliasError,
    email_of,
    forget,
    is_valid,
    load_aliases,
    set_alias,
)
from tests.tmpdir import TempDirTestCase


class ValidityTest(TempDirTestCase):
    def test_letters_digits_and_the_three_separators_make_an_alias(self) -> None:
        for alias in ("work", "Work2", "a", "my.work-account_1", "7up", "a" * MAX_LENGTH):
            with self.subTest(alias):
                self.assertTrue(is_valid(alias))

    def test_anything_else_is_no_alias(self) -> None:
        refused = (
            "",
            "a" * (MAX_LENGTH + 1),
            "2",
            "007",
            ".work",
            "-work",
            "_work",
            "my work",
            "me@work",
            "工作",
            "work\n",
        )
        for alias in refused:
            with self.subTest(alias):
                self.assertFalse(is_valid(alias))


class AliasesTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "aliases.json"

    def test_nothing_is_named_until_the_user_names_it(self) -> None:
        self.assertEqual(load_aliases(self.path), {})

    def test_an_alias_is_kept_per_account_and_naming_again_replaces_it(self) -> None:
        set_alias("a@x.com", "work", self.path)
        set_alias("b@x.com", "home", self.path)
        set_alias("a@x.com", "office", self.path)
        self.assertEqual(load_aliases(self.path), {"a@x.com": "office", "b@x.com": "home"})

    def test_setting_an_alias_says_what_is_kept_and_keeps_the_case_as_typed(self) -> None:
        self.assertEqual(set_alias("a@x.com", "Work", self.path), "Work")
        self.assertEqual(load_aliases(self.path), {"a@x.com": "Work"})

    def test_an_empty_alias_takes_the_name_away(self) -> None:
        set_alias("a@x.com", "work", self.path)
        set_alias("b@x.com", "home", self.path)
        self.assertEqual(set_alias("a@x.com", "", self.path), "")
        self.assertEqual(load_aliases(self.path), {"b@x.com": "home"})

    def test_an_account_may_keep_its_own_alias_in_another_letter_case(self) -> None:
        set_alias("a@x.com", "work", self.path)
        set_alias("a@x.com", "WORK", self.path)
        self.assertEqual(load_aliases(self.path), {"a@x.com": "WORK"})

    def test_two_accounts_never_share_an_alias_whatever_its_case(self) -> None:
        set_alias("a@x.com", "work", self.path)
        with self.assertRaises(AliasError) as caught:
            set_alias("b@x.com", "WORK", self.path)
        self.assertIn("a@x.com", str(caught.exception))
        self.assertEqual(load_aliases(self.path), {"a@x.com": "work"})

    def test_an_alias_that_does_not_fit_is_explained_and_changes_nothing(self) -> None:
        set_alias("a@x.com", "work", self.path)
        for alias in ("12", "my work", "x" * (MAX_LENGTH + 1), "me@work"):
            with self.subTest(alias), self.assertRaises(AliasError) as caught:
                set_alias("a@x.com", alias, self.path)
            self.assertIn("别名只能用", str(caught.exception))
        self.assertEqual(load_aliases(self.path), {"a@x.com": "work"})

    def test_the_account_called_by_an_alias_is_found_whatever_its_case(self) -> None:
        aliases = {"a@x.com": "Work", "b@x.com": "home"}
        self.assertEqual(email_of("work", aliases), "a@x.com")
        self.assertEqual(email_of("HOME", aliases), "b@x.com")
        self.assertIsNone(email_of("office", aliases))
        self.assertIsNone(email_of("", aliases))

    def test_forgetting_drops_only_that_account(self) -> None:
        set_alias("a@x.com", "work", self.path)
        set_alias("b@x.com", "home", self.path)
        forget("a@x.com", self.path)
        self.assertEqual(load_aliases(self.path), {"b@x.com": "home"})

    def test_forgetting_an_account_without_an_alias_writes_nothing(self) -> None:
        forget("a@x.com", self.path)
        self.assertFalse(self.path.exists())

    def test_an_entry_that_is_no_alias_counts_as_not_set(self) -> None:
        bad = {
            "digits@x.com": "42",
            "space@x.com": "my work",
            "number@x.com": 7,
            "none@x.com": None,
            "empty@x.com": "",
            "good@x.com": "work",
        }
        self.path.write_text(json.dumps(bad), encoding="utf-8")
        self.assertEqual(load_aliases(self.path), {"good@x.com": "work"})

    def test_a_file_that_is_no_aliases_object_counts_as_nothing_set(self) -> None:
        for content in ("not json", "[1, 2]", "7", ""):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                self.assertEqual(load_aliases(self.path), {})

    def test_an_alias_the_file_holds_twice_is_not_a_reason_to_refuse_either_owner(self) -> None:
        self.path.write_text(json.dumps({"a@x.com": "work", "b@x.com": "WORK"}), encoding="utf-8")
        set_alias("a@x.com", "office", self.path)
        self.assertEqual(load_aliases(self.path), {"a@x.com": "office", "b@x.com": "WORK"})

    def test_edits_made_at_the_same_time_are_all_kept(self) -> None:
        emails = [f"{n}@x.com" for n in range(12)]
        editors = [
            threading.Thread(target=set_alias, args=(email, f"name{n}", self.path))
            for n, email in enumerate(emails)
        ]
        for editor in editors:
            editor.start()
        for editor in editors:
            editor.join()
        self.assertEqual(
            load_aliases(self.path), {email: f"name{n}" for n, email in enumerate(emails)}
        )

    def test_a_place_that_cannot_be_written_is_reported_not_raised_raw(self) -> None:
        blocker = self.tmp / "not-a-directory"
        blocker.write_text("", encoding="utf-8")
        with self.assertRaises(AliasError) as caught:
            set_alias("a@x.com", "work", blocker / "aliases.json")
        self.assertIn("没能保存", str(caught.exception))
