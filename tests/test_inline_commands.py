"""Which messages typed into a session are commands of ours, and what each one asks."""

from __future__ import annotations

import unittest

from agylib.inline_commands import (
    STATS_USAGE,
    SWAP_USAGE,
    WEIGHT_USAGE,
    Command,
    Doctor,
    Help,
    ListAccounts,
    Misused,
    SetWeight,
    ShowStats,
    Swap,
    parse,
)
from agylib.stats_query import Period, Query, Source


class OurCommandsTest(unittest.TestCase):
    def test_each_command_is_read_as_what_it_asks(self) -> None:
        cases: dict[str, Command] = {
            "/swap": ListAccounts(),
            "/accounts": ListAccounts(),
            "/swap 2": Swap("2"),
            "/swap a@x.com": Swap("a@x.com"),
            "/swap auto": Swap(""),
            "/swap weight b 30": SetWeight("b", "30"),
            "/swap priority b 30": SetWeight("b", "30"),
            "/swap wt b 30": SetWeight("b", "30"),
            "/weight b 30": SetWeight("b", "30"),
            "/doctor": Doctor(),
            "/stats": ShowStats(Query()),
            "/stats 7d": ShowStats(Query()),
            "/stats today": ShowStats(Query(period=Period.TODAY)),
            "/stats 30d --model neon": ShowStats(Query(period=Period.MONTH, model="neon")),
            "/stats --source=desktop all --52w": ShowStats(
                Query(period=Period.ALL, source=Source.DESKTOP, full_year=True)
            ),
            "/stats --plain --width 120": ShowStats(Query(plain=True, columns=120)),
            "/stats 30d --json": ShowStats(Query(period=Period.MONTH, as_json=True)),
            "/stats --no-cache": ShowStats(Query(reread=True)),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text), expected)

    def test_case_and_surrounding_space_do_not_matter(self) -> None:
        self.assertEqual(parse("  /SWAP   Auto \n"), Swap(""))
        self.assertEqual(parse("/Doctor"), Doctor())

    def test_the_account_is_kept_as_typed(self) -> None:
        self.assertEqual(parse("/swap Ab@X.com"), Swap("Ab@X.com"))

    def test_the_words_of_agy_bar_for_the_list_and_the_best_account_are_understood(self) -> None:
        for text in ("/swap ls", "/swap LIST", "/swap status", "/swap ?"):
            with self.subTest(text=text):
                self.assertEqual(parse(text), ListAccounts())
        for text in ("/swap next", "/swap Next"):
            with self.subTest(text=text):
                self.assertEqual(parse(text), Swap(""))

    def test_a_word_of_the_command_is_never_looked_for_in_the_e_mails(self) -> None:
        # `ls` is part of "bills@x.com"; it must list, not move the session there.
        self.assertEqual(parse("/swap ls"), ListAccounts())
        self.assertEqual(parse("/swap bills"), Swap("bills"))

    def test_a_command_written_the_wrong_way_is_told_how_to_be_written(self) -> None:
        cases = {
            "/swap 1 2": SWAP_USAGE,
            "/swap refresh": SWAP_USAGE,
            "/swap cancel": SWAP_USAGE,
            "/swap ls 2": SWAP_USAGE,
            "/swap --now": SWAP_USAGE,
            "/swap --refresh 2": SWAP_USAGE,
            "/weight b": WEIGHT_USAGE,
            "/weight": WEIGHT_USAGE,
            "/weight a b c": WEIGHT_USAGE,
            "/swap weight b": WEIGHT_USAGE,
            "/doctor now": "/doctor",
            "/accounts all": "/accounts",
            "/stats yesterday": STATS_USAGE,
            "/stats --model": STATS_USAGE,
            "/stats --source web": STATS_USAGE,
            "/stats --source ledger": STATS_USAGE,
            "/stats --width 20": STATS_USAGE,
            "/stats --refresh": STATS_USAGE,
            "/stats 7d 30d --palette": STATS_USAGE,
        }
        for text, usage in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text), Misused(usage))


class PrefixedCommandsTest(unittest.TestCase):
    def test_agy_bar_commands_work_with_either_prefix(self) -> None:
        for prefix in ("/agy-bar", "/agy-auto"):
            with self.subTest(prefix=prefix):
                self.assertEqual(parse(f"{prefix} swap 2"), Swap("2"))
                self.assertEqual(parse(f"{prefix} swap ls"), ListAccounts())
                self.assertEqual(parse(f"{prefix} accounts"), ListAccounts())
                self.assertEqual(parse(f"{prefix} weight b 30"), SetWeight("b", "30"))
                self.assertEqual(parse(f"{prefix} doctor"), Doctor())
                self.assertEqual(parse(f"{prefix} stats"), ShowStats(Query()))
                self.assertEqual(
                    parse(f"{prefix} stats today"), ShowStats(Query(period=Period.TODAY))
                )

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
