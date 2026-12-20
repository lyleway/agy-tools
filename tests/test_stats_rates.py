"""The prices the cost estimate uses."""

from __future__ import annotations

import json

from agylib.stats_rates import BUILT_IN_RATES, SNAPSHOT_DATE, Prices, Rate, load_prices
from tests.tmpdir import TempDirTestCase

NEON = Rate(3.0, 15.0, 0.15)


class BuiltInRatesTest(TempDirTestCase):
    def test_every_built_in_price_is_a_sensible_one(self) -> None:
        for key, rate in BUILT_IN_RATES.items():
            with self.subTest(key):
                self.assertTrue(0 < rate.cache_read <= rate.input < rate.output, rate)

    def test_the_snapshot_is_dated(self) -> None:
        self.assertRegex(SNAPSHOT_DATE, r"^\d{4}-\d{2}-\d{2}$")

    def test_a_model_is_priced_by_its_id_only(self) -> None:
        prices = Prices({})
        self.assertEqual(prices.rate_of("gemini-4-neon"), NEON)
        self.assertEqual(prices.rate_of("claude-sonnet-5-5"), Rate(2.0, 10.0, 0.1))
        for key in (
            "",
            "neon",
            "gemini-4-neon-pro",
            "Gemini-4-Neon",
            "claude-sonnet",
            "gpt-oss-120b",
        ):
            with self.subTest(key):
                self.assertIsNone(prices.rate_of(key))

    def test_the_ids_agy_gives_models_the_makers_list_otherwise_are_priced_as_those(self) -> None:
        prices = Prices({})
        self.assertEqual(prices.rate_of("gemini-4-helium"), prices.rate_of("gemini-helium"))
        self.assertEqual(
            prices.rate_of("claude-opus-4-6-thinking"), BUILT_IN_RATES["claude-opus-4-6"]
        )
        self.assertIsNotNone(prices.rate_of("gemini-4-helium"))


class CustomRatesTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.file = self.tmp / "rates.json"

    def load(self, content: object) -> Prices:
        self.file.write_text(
            content if isinstance(content, str) else json.dumps(content), encoding="utf-8"
        )
        return load_prices(self.file)

    def test_a_price_the_user_gave_is_used_and_wins_over_the_built_in_one(self) -> None:
        prices = self.load(
            {
                "gemini-4-neon": {"input": 1, "output": 2, "cache_read": 0.5},
                "my-model": {"input": 4, "output": 8},
            }
        )
        self.assertEqual(prices.rate_of("gemini-4-neon"), Rate(1.0, 2.0, 0.5))
        self.assertEqual(prices.rate_of("my-model"), Rate(4.0, 8.0, 4.0))
        self.assertEqual(prices.ignored, ())
        self.assertEqual(prices.rate_of("gemini-4-argon"), BUILT_IN_RATES["gemini-4-argon"])

    def test_the_name_of_a_model_is_matched_the_way_models_are_identified(self) -> None:
        prices = self.load({" Claude-Sonnet-5-5-High ": {"input": 1, "output": 2}})
        self.assertEqual(prices.rate_of("claude-sonnet-5-5"), Rate(1.0, 2.0, 1.0))

    def test_a_price_given_for_an_id_also_prices_the_model_listed_under_the_other(self) -> None:
        prices = self.load({"gemini-helium": {"input": 1, "output": 2}})
        self.assertEqual(prices.rate_of("gemini-4-helium"), Rate(1.0, 2.0, 1.0))

    def test_a_cached_read_that_is_free_is_allowed(self) -> None:
        prices = self.load({"m": {"input": 1, "output": 2, "cache_read": 0}})
        self.assertEqual(prices.rate_of("m"), Rate(1.0, 2.0, 0.0))

    def test_an_entry_that_cannot_be_right_is_ignored_and_named(self) -> None:
        prices = self.load(
            {
                "ok": {"input": 1, "output": 2},
                "zero": {"input": 0, "output": 2},
                "negative": {"input": -1, "output": 2},
                "huge input": {"input": 501, "output": 2},
                "huge output": {"input": 1, "output": 1001},
                "no output": {"input": 1},
                "text": {"input": "1", "output": 2},
                "flag": {"input": True, "output": 2},
                "cache dearer than twice": {"input": 1, "output": 2, "cache_read": 2.5},
                "cache negative": {"input": 1, "output": 2, "cache_read": -1},
                "cache text": {"input": 1, "output": 2, "cache_read": "x"},
                "not an object": [1, 2],
                "": {"input": 1, "output": 2},
            }
        )
        self.assertEqual(set(prices.custom), {"ok"})
        self.assertEqual(
            set(prices.ignored),
            {
                "zero",
                "negative",
                "huge input",
                "huge output",
                "no output",
                "text",
                "flag",
                "cache dearer than twice",
                "cache negative",
                "cache text",
                "not an object",
                "",
            },
        )

    def test_a_number_that_is_not_finite_is_ignored(self) -> None:
        prices = self.load(
            '{"nan": {"input": NaN, "output": 1}, "inf": {"input": 1, "output": Infinity}}'
        )
        self.assertEqual((dict(prices.custom), set(prices.ignored)), ({}, {"nan", "inf"}))

    def test_no_file_means_the_user_set_no_prices(self) -> None:
        self.assertEqual(load_prices(self.file), Prices({}))

    def test_a_file_that_holds_no_prices_object_is_ignored_as_a_whole_and_named(self) -> None:
        for text in ("", "not json", "[]", "7", "null"):
            with self.subTest(text):
                self.assertEqual(self.load(text), Prices({}, (self.file.name,)))

    def test_a_file_that_cannot_be_read_is_ignored_as_a_whole_and_named(self) -> None:
        self.file.mkdir()
        self.assertEqual(load_prices(self.file), Prices({}, (self.file.name,)))

    def test_a_file_with_a_byte_order_mark_is_read(self) -> None:
        self.file.write_bytes(b"\xef\xbb\xbf" + b'{"m": {"input": 1, "output": 2}}')
        self.assertEqual(load_prices(self.file).rate_of("m"), Rate(1.0, 2.0, 1.0))
