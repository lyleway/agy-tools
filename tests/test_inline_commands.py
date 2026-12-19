"""Which messages typed into a session are commands of ours, and what each one asks."""

from __future__ import annotations

import unittest

from agylib.inline_commands import (
    SWAP_USAGE,
    WEIGHT_USAGE,
    Command,
    Doctor,
    Help,
    ListAccounts,
    Misused,
    NotProvided,
    SetWeight,
    Swap,
    parse,
)


class OurCommandsTest(unittest.TestCase):
    def test_each_command_is_read_as_what_it_asks(self) -> None:
        cases: dict[str, Command] = {
            "/swap": ListAccounts(),
            "/accounts": ListAccounts(),
            "/swap 2": Swap("2"),
            "/swap a@x.com": Swap("a@x.com"),
            "/swap auto": Swap(""),
            "/swap weight b 30": SetWeight("b", "30"),
            "/weight b 30": SetWeight("b", "30"),
            "/doctor": Doctor(),
            "/stats": NotProvided("stats"),
            "/stats 7d": NotProvided("stats"),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text), expected)

    def test_case_and_surrounding_space_do_not_matter(self) -> None:
        self.assertEqual(parse("  /SWAP   Auto \n"), Swap(""))
        self.assertEqual(parse("/Doctor"), Doctor())

    def test_the_account_is_kept_as_typed(self) -> None:
        self.assertEqual(parse("/swap Ab@X.com"), Swap("Ab@X.com"))

    def test_a_command_written_the_wrong_way_is_told_how_to_be_written(self) -> None:
        cases = {
            "/swap 1 2": SWAP_USAGE,
            "/weight b": WEIGHT_USAGE,
            "/weight": WEIGHT_USAGE,
            "/weight a b c": WEIGHT_USAGE,
            "/swap weight b": WEIGHT_USAGE,
            "/doctor now": "/doctor",
            "/accounts all": "/accounts",
        }
        for text, usage in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text), Misused(usage))


class PrefixedCommandsTest(unittest.TestCase):
    def test_agy_bar_commands_work_with_either_prefix(self) -> None:
        for prefix in ("/agy-bar", "/agy-auto"):
            with self.subTest(prefix=prefix):
                self.assertEqual(parse(f"{prefix} swap 2"), Swap("2"))
                self.assertEqual(parse(f"{prefix} accounts"), ListAccounts())
                self.assertEqual(parse(f"{prefix} weight b 30"), SetWeight("b", "30"))
                self.assertEqual(parse(f"{prefix} doctor"), Doctor())
                self.assertEqual(parse(f"{prefix} stats"), NotProvided("stats"))

    def test_behind_our_prefix_nothing_is_left_to_agy(self) -> None:
        for text in ("/agy-bar", "/agy-auto", "/agy-bar refresh", "/agy-bar nonsense now"):
            with self.subTest(text=text):
                self.assertEqual(parse(text), Help())


class NotOursTest(unittest.TestCase):
    def test_anything_else_is_left_to_agy(self) -> None:
        for text in (
            "",
            "   ",
            "hello",
            "swap 2",
            "please /swap",
            "/model",
            "/usage",
            "/resume",
            "/my-own-skill now",
            "/swapx",
            "/ swap",
            "//swap",
        ):
            with self.subTest(text=text):
                self.assertIsNone(parse(text))


if __name__ == "__main__":
    unittest.main()
