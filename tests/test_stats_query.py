"""The words that choose a usage report."""

from __future__ import annotations

import unittest

from agylib.stats_query import Palette, Period, Query, Source, parse_options


class ParseOptionsTest(unittest.TestCase):
    def test_no_words_ask_for_the_default_report(self) -> None:
        self.assertEqual(parse_options([]), Query())
        self.assertEqual(Query(), Query(Period.WEEK, Source.ALL, "", Palette.PURPLE, False))

    def test_a_period_is_a_word_in_any_letter_case(self) -> None:
        for word, period in (("today", Period.TODAY), ("7d", Period.WEEK), ("30D", Period.MONTH)):
            with self.subTest(word):
                self.assertEqual(parse_options([word]), Query(period=period))
        self.assertEqual(parse_options(["ALL"]), Query(period=Period.ALL))

    def test_every_option_can_be_given_in_any_order(self) -> None:
        expected = Query(Period.ALL, Source.CLI, "Neon", Palette.GREEN, True)
        for words in (
            ["all", "--model", "Neon", "--source", "CLI", "--palette", "Green", "--52w"],
            ["--52w", "--palette", "green", "--source", "cli", "--model", "Neon", "all"],
            ["--model=Neon", "--source=cli", "--palette=GREEN", "--52W", "ALL"],
        ):
            with self.subTest(words):
                self.assertEqual(parse_options(words), expected)

    def test_the_word_after_an_option_is_its_value_whatever_it_looks_like(self) -> None:
        self.assertEqual(parse_options(["--model", "7d"]), Query(model="7d"))
        self.assertEqual(parse_options(["--model=a=b"]), Query(model="a=b"))

    def test_the_last_period_given_counts(self) -> None:
        self.assertEqual(parse_options(["7d", "30d"]), Query(period=Period.MONTH))

    def test_words_that_make_no_sense_are_refused(self) -> None:
        for words in (
            ["week"],
            ["--json"],
            ["7d", "now"],
            ["--source", "web"],
            ["--source=web"],
            ["--palette", "red"],
            ["--model"],
            ["--model", ""],
            ["--model="],
            ["--model", "  "],
            ["--palette"],
            ["--52w=1"],
        ):
            with self.subTest(words):
                self.assertIsNone(parse_options(words))


if __name__ == "__main__":
    unittest.main()
