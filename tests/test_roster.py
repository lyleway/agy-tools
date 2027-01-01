"""Editing the account list."""

from __future__ import annotations

import json
import unittest

from agylib.account_aliases import load_aliases, set_alias
from agylib.account_subscriptions import load_subscriptions, set_subscription
from agylib.account_weights import load_weights, set_weight
from agylib.accounts import load_accounts
from agylib.roster import add_account, remove_account
from agylib.rotation_groups import assign, load_rotation_groups
from tests.support import ACCOUNTS
from tests.tmpdir import TempDirTestCase

A, B, C = ACCOUNTS


class RosterTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.accounts = self.tmp / "sub" / "accounts.txt"
        self.groups = self.tmp / "sub" / "rotation-groups.json"
        # Groups already exist (none assigned yet), so nothing is carried over from older lists.
        self.groups.parent.mkdir()
        self.groups.write_text("{}", encoding="utf-8")

    def test_adding_creates_the_file_and_appends_in_order(self) -> None:
        self.assertTrue(add_account(A, self.accounts))
        self.assertTrue(add_account(B, self.accounts))
        self.assertEqual(load_accounts(self.accounts), [A, B])

    def test_adding_a_listed_account_changes_nothing(self) -> None:
        add_account(A, self.accounts)
        self.assertFalse(add_account(A, self.accounts))
        self.assertEqual(load_accounts(self.accounts), [A])

    def test_a_new_account_is_in_no_group(self) -> None:
        for email in (A, B):
            add_account(email, self.accounts)
        assign(A, "Pro", self.accounts, self.groups)
        add_account(C, self.accounts)
        self.assertEqual(load_rotation_groups(self.accounts, self.groups).ungrouped, (B, C))

    def test_removing_drops_the_account_from_the_list_and_from_its_group(self) -> None:
        for email in (A, B, C):
            add_account(email, self.accounts)
        assign(A, "Pro", self.accounts, self.groups)
        assign(B, "Pro", self.accounts, self.groups)
        remove_account(B, self.accounts, self.groups)
        self.assertEqual(load_accounts(self.accounts), [A, C])
        groups = load_rotation_groups(self.accounts, self.groups)
        self.assertEqual((groups.members, groups.group_of(B)), ({"Pro": (A,)}, None))
        # Added back, it does not return to the group it left.
        add_account(B, self.accounts)
        self.assertIsNone(load_rotation_groups(self.accounts, self.groups).group_of(B))

    def test_removing_forgets_the_weight_alias_subscription_and_warmup_of_the_account(self) -> None:
        weights = self.tmp / "weights.json"
        aliases = self.tmp / "aliases.json"
        subscriptions = self.tmp / "subscriptions.json"
        warmup_file = self.tmp / "warmup.json"
        for email in (A, B):
            add_account(email, self.accounts)
        set_weight(A, 80, weights)
        set_weight(B, 20, weights)
        set_alias(A, "work", aliases)
        set_alias(B, "home", aliases)
        set_subscription(A, plan="Pro", path=subscriptions)
        set_subscription(B, plan="Ultra", path=subscriptions)
        warmup_file.write_text(
            json.dumps(
                {
                    "accounts": {
                        A: {"gemini": {"attempt_at": 1.0}},
                        B: {"claude": {"attempt_at": 2.0}},
                    }
                }
            ),
            encoding="utf-8",
        )
        remove_account(A, self.accounts, self.groups, weights, aliases, subscriptions, warmup_file)
        self.assertEqual(load_weights(weights), {B: 20})
        self.assertEqual(load_aliases(aliases), {B: "home"})
        self.assertEqual(list(load_subscriptions(subscriptions)), [B])
        self.assertEqual(
            json.loads(warmup_file.read_text(encoding="utf-8")),
            {"accounts": {B: {"claude": {"attempt_at": 2.0}}}},
        )

    def test_removing_an_unknown_account_is_fine(self) -> None:
        add_account(A, self.accounts)
        remove_account(B, self.accounts, self.groups)
        self.assertEqual(load_accounts(self.accounts), [A])


if __name__ == "__main__":
    unittest.main()
