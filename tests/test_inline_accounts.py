"""The accounts a user typing in a session is shown, and how they name one."""

from __future__ import annotations

import unittest

from agylib.account_aliases import set_alias
from agylib.account_weights import DEFAULT_WEIGHT, set_weight
from agylib.accounts import BACKUP_SERVICE
from agylib.catalog import Model
from agylib.inline_accounts import AccountRow, Ambiguous, resolve
from agylib.quota import AccountQuota, Bucket
from tests.inline_env import A, B, C, InlineTestCase
from tests.quota_figures import ok

FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")


class RosterTest(InlineTestCase):
    def test_every_listed_account_in_list_order_with_its_group_and_default_weight(self) -> None:
        self.put_groups({A: "Pro", C: "个人"})
        roster = self.roster()
        self.assertEqual([row.email for row in roster.rows], [A, B, C])
        self.assertEqual([row.group for row in roster.rows], ["Pro", None, "个人"])
        self.assertEqual({row.weight for row in roster.rows}, {DEFAULT_WEIGHT})
        self.assertTrue(all(row.has_login for row in roster.rows))

    def test_a_chosen_weight_is_shown(self) -> None:
        set_weight(B, 80, self.weights_file)
        self.assertEqual([row.weight for row in self.roster().rows], [DEFAULT_WEIGHT, 80, 50])

    def test_an_alias_is_carried_by_its_account_and_the_others_have_none(self) -> None:
        set_alias(B, "work", self.aliases_file)
        self.assertEqual([row.alias for row in self.roster().rows], ["", "work", ""])

    def test_an_account_without_a_stored_login_is_flagged(self) -> None:
        self.keychain.delete(BACKUP_SERVICE, C)
        self.assertEqual([row.has_login for row in self.roster().rows], [True, True, False])

    def test_quota_never_looked_at_is_not_a_figure_and_has_no_age(self) -> None:
        roster = self.roster()
        self.assertEqual([row.view for row in roster.rows], [None, None, None])
        self.assertIsNone(roster.age_seconds)

    def test_the_cached_quota_and_its_age_are_shown(self) -> None:
        self.put_quota(A, ok(gw=40), at=self.NOW - 120)
        self.put_quota(B, ok(gw=70), at=self.NOW - 30)
        roster = self.roster()
        view = roster.rows[0].view
        assert view is not None
        self.assertEqual(view.quota.buckets["gw"], Bucket(40))
        self.assertIsNone(roster.rows[2].view)
        # The age of the oldest look, so the user knows how far to trust the figures.
        self.assertEqual(roster.age_seconds, 120)

    def test_the_model_lists_are_carried_for_the_checks_that_need_them(self) -> None:
        self.put_models(A, [FLASH])
        self.assertTrue(self.roster().catalog.offers(A, FLASH.id))

    def test_row_of_finds_an_account_by_its_email(self) -> None:
        roster = self.roster()
        self.assertEqual(roster.row_of(B), roster.rows[1])
        self.assertIsNone(roster.row_of("nobody@x.com"))
        self.assertIsNone(roster.row_of(""))

    def test_a_probe_that_failed_has_no_figures_to_show(self) -> None:
        self.put_quota(A, AccountQuota("timeout"))
        view = self.roster().rows[0].view
        assert view is not None
        self.assertTrue(view.quota.failed)


class ResolveTest(InlineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.rows = self.roster().rows

    def test_a_number_is_a_position_in_the_list_starting_at_one(self) -> None:
        self.assertEqual(resolve(self.rows, "1"), self.rows[0])
        self.assertEqual(resolve(self.rows, " 3 "), self.rows[2])

    def test_a_number_outside_the_list_names_nothing(self) -> None:
        for text in ("0", "4", "99"):
            with self.subTest(text=text):
                self.assertIsNone(resolve(self.rows, text))

    def test_an_email_names_its_account_whatever_the_case(self) -> None:
        self.assertEqual(resolve(self.rows, "B@X.com"), self.rows[1])

    def test_part_of_one_email_names_its_account(self) -> None:
        self.assertEqual(resolve(self.rows, "c@"), self.rows[2])

    def test_part_of_several_emails_is_ambiguous(self) -> None:
        found = resolve(self.rows, "@x.com")
        self.assertEqual(found, Ambiguous(tuple(self.rows)))

    def test_what_fits_nothing_names_nothing(self) -> None:
        for text in ("nobody", "", "   "):
            with self.subTest(text=text):
                self.assertIsNone(resolve(self.rows, text))

    def named(self) -> tuple[AccountRow, ...]:
        set_alias(A, "Work", self.aliases_file)
        set_alias(C, "home", self.aliases_file)
        return self.roster().rows

    def test_an_alias_names_its_account_whatever_the_case(self) -> None:
        rows = self.named()
        self.assertEqual(resolve(rows, "work"), rows[0])
        self.assertEqual(resolve(rows, " HOME "), rows[2])

    def test_only_the_whole_alias_names_an_account(self) -> None:
        rows = self.named()
        self.assertIsNone(resolve(rows, "wor"))
        self.assertIsNone(resolve(rows, "work2"))

    def test_an_alias_wins_over_a_part_of_another_accounts_email(self) -> None:
        set_alias(C, "a", self.aliases_file)
        rows = self.roster().rows
        # "a" is in every address of the list, and still means the account called "a".
        self.assertEqual(resolve(rows, "a"), rows[2])

    def test_a_number_is_a_position_even_when_it_is_part_of_an_alias(self) -> None:
        set_alias(C, "work1", self.aliases_file)
        rows = self.roster().rows
        self.assertEqual(resolve(rows, "1"), rows[0])

    def test_a_full_email_wins_over_longer_ones_that_contain_it(self) -> None:
        self.accounts_file.write_text(f"{A}\nxa@x.com\n", encoding="utf-8")
        rows = self.roster().rows
        self.assertEqual(resolve(rows, A), rows[0])


if __name__ == "__main__":
    unittest.main()
