"""`agy-core alias`: look at and change the short name that stands for an account."""

from __future__ import annotations

import unittest
from collections.abc import Mapping

from agylib.account_aliases import load_aliases
from tests.core_command import A, B, C, CoreCommandTest


class AliasCommandTest(CoreCommandTest):
    def stored(self) -> dict[str, str]:
        return load_aliases(self.env.account_aliases_file)

    def aliases_listed(self) -> list[object]:
        listed = self.result("accounts")["accounts"]
        assert isinstance(listed, list)
        accounts: list[Mapping[str, object]] = listed
        return [item["alias"] for item in accounts]

    def test_an_account_has_no_alias_until_one_is_set(self) -> None:
        self.assertEqual(self.result("alias", A), {"alias": ""})
        self.assertEqual(self.stored(), {})

    def test_setting_an_alias_is_remembered(self) -> None:
        self.assertEqual(self.result("alias", A, "work"), {"alias": "work"})
        self.assertEqual(self.result("alias", A), {"alias": "work"})
        self.assertEqual(self.stored(), {A: "work"})

    def test_an_empty_alias_takes_the_name_away(self) -> None:
        self.result("alias", A, "work")
        self.assertEqual(self.result("alias", A, ""), {"alias": ""})
        self.assertEqual(self.stored(), {})

    def test_a_name_after_the_separator_is_the_value_whatever_it_looks_like(self) -> None:
        # The app sends the alias after `--`, so a name with a leading dash is not an option.
        self.assertEqual(self.result("alias", A, "--", "work"), {"alias": "work"})
        code, out, _ = self.run_command("alias", A, "--", "-work")
        self.assertEqual(code, 1)
        self.assertIn("别名只能用", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.result("alias", A, "--", ""), {"alias": ""})
        self.assertEqual(self.stored(), {})

    def test_the_accounts_the_app_lists_carry_their_aliases(self) -> None:
        self.result("alias", B, "home")
        self.result("alias", C, "Lab-2")
        self.assertEqual(self.aliases_listed(), ["", "home", "Lab-2"])

    def test_an_alias_that_does_not_fit_is_explained_and_saves_nothing(self) -> None:
        self.result("alias", A, "work")
        for alias in ("12", "my work", "x" * 40):
            with self.subTest(alias):
                code, out, _ = self.run_command("alias", A, alias)
                self.assertEqual(code, 1)
                self.assertIn("别名只能用", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored(), {A: "work"})

    def test_an_alias_another_account_has_is_refused_and_says_whose_it_is(self) -> None:
        self.result("alias", A, "work")
        code, out, _ = self.run_command("alias", B, "WORK")
        self.assertEqual(code, 1)
        self.assertIn(A, str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored(), {A: "work"})

    def test_an_account_that_is_not_listed_is_an_error_and_gets_no_alias(self) -> None:
        code, out, _ = self.run_command("alias", "nobody@x.com", "work")
        self.assertEqual(code, 1)
        self.assertIn("不在账号列表", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored(), {})

    def test_removing_an_account_forgets_its_alias_so_the_name_is_free_again(self) -> None:
        self.result("alias", A, "work")
        self.result("alias", B, "home")
        self.result("remove", A)
        self.assertEqual(self.stored(), {B: "home"})
        self.assertEqual(self.result("alias", C, "work"), {"alias": "work"})


if __name__ == "__main__":
    unittest.main()
