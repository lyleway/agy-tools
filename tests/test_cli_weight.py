"""`agy-core weight`: look at and change how strongly automatic switching prefers an account."""

from __future__ import annotations

import unittest
from collections.abc import Mapping

from agylib.account_weights import DEFAULT_WEIGHT, load_weights
from tests.core_command import A, B, C, CoreCommandTest


class WeightCommandTest(CoreCommandTest):
    def stored(self) -> dict[str, int]:
        return load_weights(self.env.account_weights_file)

    def weights_listed(self) -> list[object]:
        listed = self.result("accounts")["accounts"]
        assert isinstance(listed, list)
        accounts: list[Mapping[str, object]] = listed
        return [item["weight"] for item in accounts]

    def test_an_account_has_the_default_weight_until_one_is_set(self) -> None:
        self.assertEqual(self.result("weight", A), {"weight": DEFAULT_WEIGHT})
        self.assertEqual(self.stored(), {})

    def test_setting_a_weight_is_remembered(self) -> None:
        self.assertEqual(self.result("weight", A, "80"), {"weight": 80})
        self.assertEqual(self.result("weight", A), {"weight": 80})
        self.assertEqual(self.stored(), {A: 80})

    def test_the_accounts_the_app_lists_carry_their_weights(self) -> None:
        self.result("weight", B, "20")
        self.result("weight", C, "100")
        self.assertEqual(self.weights_listed(), [DEFAULT_WEIGHT, 20, 100])

    def test_a_weight_outside_the_range_is_explained_and_saves_nothing(self) -> None:
        self.result("weight", A, "80")
        for weight in ("0", "101", "-3"):
            with self.subTest(weight):
                code, out, _ = self.run_command("weight", A, weight)
                self.assertEqual(code, 1)
                self.assertIn("1 到 100", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored(), {A: 80})

    def test_a_weight_that_is_no_number_is_refused_by_the_parser(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_command("weight", A, "heavy")
        self.assertEqual(caught.exception.code, 2)

    def test_an_account_that_is_not_listed_is_an_error_and_gets_no_weight(self) -> None:
        code, out, _ = self.run_command("weight", "nobody@x.com", "80")
        self.assertEqual(code, 1)
        self.assertIn("不在账号列表", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored(), {})

    def test_removing_an_account_forgets_its_weight(self) -> None:
        self.result("weight", A, "80")
        self.result("weight", B, "20")
        self.result("remove", B)
        self.assertEqual(self.stored(), {A: 80})


if __name__ == "__main__":
    unittest.main()
