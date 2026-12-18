"""The model catalog: parsing `agy models`, and remembering what each account lists."""

from __future__ import annotations

import json
import unittest

from agylib.backoff import MAX_RETRY_AFTER_SECONDS, RETRY_AFTER_SECONDS
from agylib.catalog import (
    CATALOG_TTL_SECONDS,
    Listing,
    Model,
    ModelCatalog,
    parse_models,
)
from tests.support import FIXTURES
from tests.tmpdir import TempDirTestCase

NOW = 1_000_000.0
OUTPUT = "gemini-3.8-flash-high\tGemini 3.8 Flash (High)\nclaude-sonnet-4-6\tClaude Sonnet 4.6\n"
LISTED = [
    Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)"),
    Model("claude-sonnet-4-6", "Claude Sonnet 4.6"),
]
STANDARD = parse_models((FIXTURES / "agy_models_standard.txt").read_text(encoding="utf-8"))
GEMINI_4 = parse_models((FIXTURES / "agy_models_gemini4.txt").read_text(encoding="utf-8"))


class ParseModelsTest(unittest.TestCase):
    def test_reads_id_and_display_name(self) -> None:
        self.assertEqual(parse_models(OUTPUT), LISTED)

    def test_lines_without_both_columns_are_skipped(self) -> None:
        self.assertEqual(parse_models("\nlonely-id\n\t\nid\tName\n"), [Model("id", "Name")])

    def test_what_agy_printed_for_real_accounts(self) -> None:
        self.assertEqual((len(STANDARD), len(GEMINI_4)), (6, 23))
        self.assertIn(Model("gemini-4-neon-high", "Gemini 4 Neon (High)"), GEMINI_4)


class AskingTest(unittest.TestCase):
    def test_nothing_is_known_about_an_account_never_listed(self) -> None:
        catalog = ModelCatalog()
        self.assertEqual(
            (
                catalog.models("a@x.com"),
                catalog.find("a@x.com", "m"),
                catalog.offers("a@x.com", "m"),
            ),
            (None, None, False),
        )

    def test_models_are_found_by_id_for_the_account_that_lists_them(self) -> None:
        catalog = ModelCatalog()
        catalog.record("a@x.com", LISTED, NOW)
        self.assertEqual(catalog.models("a@x.com"), tuple(LISTED))
        self.assertEqual(catalog.find("a@x.com", "claude-sonnet-4-6"), LISTED[1])
        self.assertFalse(catalog.offers("a@x.com", "gemini-4-neon-high"))
        self.assertFalse(catalog.offers("b@x.com", "claude-sonnet-4-6"))

    def test_a_display_label_maps_to_the_id_only_for_the_account_that_lists_it(self) -> None:
        catalog = ModelCatalog()
        catalog.record("a@x.com", LISTED, NOW)
        self.assertEqual(catalog.id_for_label("a@x.com", "Claude Sonnet 4.6"), "claude-sonnet-4-6")
        self.assertEqual(
            catalog.id_for_label("a@x.com", " claude-sonnet-4-6 "), "claude-sonnet-4-6"
        )
        self.assertIsNone(catalog.id_for_label("a@x.com", "Claude Opus 4.6"))
        self.assertIsNone(catalog.id_for_label("b@x.com", "Claude Sonnet 4.6"))
        self.assertIsNone(catalog.id_for_label("a@x.com", "  "))

    def test_an_account_with_gemini_4_lists_ids_the_others_reject(self) -> None:
        catalog = ModelCatalog()
        catalog.record("new@x.com", GEMINI_4, NOW)
        catalog.record("old@x.com", STANDARD, NOW)
        self.assertTrue(catalog.offers("new@x.com", "gemini-4-neon-high"))
        self.assertFalse(catalog.offers("old@x.com", "gemini-4-neon-high"))
        # The Claude generation differs too: the Gemini 4 account has no Claude 4.6.
        self.assertTrue(catalog.offers("old@x.com", "claude-sonnet-4-6"))
        self.assertFalse(catalog.offers("new@x.com", "claude-sonnet-4-6"))
        self.assertTrue(catalog.offers("new@x.com", "gemini-3.8-flash-high"))
        self.assertTrue(catalog.offers("old@x.com", "gemini-3.8-flash-high"))


class LifetimeTest(unittest.TestCase):
    def test_a_list_is_fresh_for_a_day(self) -> None:
        catalog = ModelCatalog()
        catalog.record("a@x.com", LISTED, NOW)
        self.assertFalse(catalog.needs_fetch("a@x.com", NOW + CATALOG_TTL_SECONDS - 1))
        self.assertTrue(catalog.needs_fetch("a@x.com", NOW + CATALOG_TTL_SECONDS))

    def test_an_account_without_a_list_needs_one(self) -> None:
        self.assertTrue(ModelCatalog().needs_fetch("a@x.com", NOW))

    def test_a_failed_fetch_is_retried_soon_but_not_at_once(self) -> None:
        catalog = ModelCatalog()
        catalog.record("a@x.com", None, NOW)
        self.assertIsNone(catalog.models("a@x.com"))
        self.assertFalse(catalog.needs_fetch("a@x.com", NOW + RETRY_AFTER_SECONDS - 1))
        self.assertTrue(catalog.needs_fetch("a@x.com", NOW + RETRY_AFTER_SECONDS))

    def test_each_consecutive_failed_fetch_doubles_the_wait_up_to_the_cap(self) -> None:
        catalog = ModelCatalog()
        at = NOW
        for wait in (60, 120, 240, 480, 960, MAX_RETRY_AFTER_SECONDS, MAX_RETRY_AFTER_SECONDS):
            catalog.record("a@x.com", None, at)
            self.assertFalse(catalog.needs_fetch("a@x.com", at + wait - 1), wait)
            self.assertTrue(catalog.needs_fetch("a@x.com", at + wait), wait)
            at += wait

    def test_a_list_that_worked_ends_the_failure_streak(self) -> None:
        catalog = ModelCatalog()
        for step in range(4):
            catalog.record("a@x.com", None, NOW + step)
        catalog.record("a@x.com", LISTED, NOW + 10)
        self.assertFalse(catalog.needs_fetch("a@x.com", NOW + 10 + CATALOG_TTL_SECONDS - 1))
        # The next failure starts again from the shortest wait, not from where the streak ended.
        catalog.record("a@x.com", None, NOW + 100)
        self.assertTrue(catalog.needs_fetch("a@x.com", NOW + 100 + RETRY_AFTER_SECONDS))

    def test_an_empty_answer_is_a_failure_not_a_list_of_nothing(self) -> None:
        catalog = ModelCatalog()
        catalog.record("a@x.com", LISTED, NOW)
        catalog.record("a@x.com", [], NOW + CATALOG_TTL_SECONDS)
        self.assertEqual(catalog.models("a@x.com"), tuple(LISTED))
        self.assertTrue(catalog.needs_fetch("a@x.com", NOW + CATALOG_TTL_SECONDS + 600))

    def test_a_failure_keeps_the_older_list_until_a_good_one_replaces_it(self) -> None:
        catalog = ModelCatalog()
        catalog.record("a@x.com", LISTED, NOW)
        catalog.record("a@x.com", None, NOW + CATALOG_TTL_SECONDS)
        self.assertEqual(catalog.models("a@x.com"), tuple(LISTED))
        catalog.record("a@x.com", LISTED[:1], NOW + CATALOG_TTL_SECONDS + 700)
        self.assertEqual(catalog.models("a@x.com"), tuple(LISTED[:1]))
        self.assertFalse(catalog.needs_fetch("a@x.com", NOW + CATALOG_TTL_SECONDS + 701))

    def test_a_list_dated_in_the_future_is_fetched_again(self) -> None:
        catalog = ModelCatalog()
        catalog.record("a@x.com", LISTED, NOW + 100)
        self.assertTrue(catalog.needs_fetch("a@x.com", NOW))


class MergingTest(unittest.TestCase):
    def test_absorb_takes_only_what_is_newer(self) -> None:
        mine, other = ModelCatalog(), ModelCatalog()
        mine.record("a@x.com", LISTED[:1], NOW)
        mine.record("b@x.com", LISTED[:1], NOW + 10)
        other.record("a@x.com", LISTED, NOW + 5)
        other.record("b@x.com", LISTED, NOW)
        other.record("c@x.com", LISTED, NOW)
        mine.absorb(other)
        self.assertEqual(mine.models("a@x.com"), tuple(LISTED))
        self.assertEqual(mine.models("b@x.com"), tuple(LISTED[:1]))
        self.assertEqual(mine.models("c@x.com"), tuple(LISTED))

    def test_retain_forgets_accounts_that_are_gone(self) -> None:
        catalog = ModelCatalog()
        for email in ("a@x.com", "gone@x.com"):
            catalog.record(email, LISTED, NOW)
        catalog.retain(["a@x.com"])
        self.assertIsNone(catalog.models("gone@x.com"))
        self.assertEqual(catalog.models("a@x.com"), tuple(LISTED))


class FileTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "cache" / "models.json"

    def test_what_was_saved_is_read_back(self) -> None:
        catalog = ModelCatalog(path=self.path)
        catalog.record("a@x.com", LISTED, NOW)
        catalog.record("b@x.com", LISTED, NOW)
        catalog.record("b@x.com", None, NOW + 1)
        catalog.save()
        loaded = ModelCatalog.load(self.path)
        for email in ("a@x.com", "b@x.com"):
            self.assertEqual(loaded.models(email), tuple(LISTED))
        self.assertFalse(loaded.needs_fetch("a@x.com", NOW + 1))
        # Whether the newest attempt failed survives too: it decides how soon to ask again.
        self.assertTrue(loaded.needs_fetch("b@x.com", NOW + 1 + RETRY_AFTER_SECONDS))
        self.assertFalse(loaded.needs_fetch("b@x.com", NOW + RETRY_AFTER_SECONDS))

    def test_the_failure_streak_survives_a_save(self) -> None:
        catalog = ModelCatalog(path=self.path)
        for step in range(3):
            catalog.record("a@x.com", None, NOW + step)
        catalog.save()
        loaded = ModelCatalog.load(self.path)
        self.assertFalse(loaded.needs_fetch("a@x.com", NOW + 2 + 240 - 1))
        self.assertTrue(loaded.needs_fetch("a@x.com", NOW + 2 + 240))

    def test_the_file_names_the_account_its_models_and_how_many_tries_failed(self) -> None:
        catalog = ModelCatalog(path=self.path)
        catalog.record("a@x.com", LISTED[:1], NOW)
        catalog.record("b@x.com", None, NOW)
        catalog.record("b@x.com", None, NOW)
        catalog.save()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(
            saved,
            {
                "accounts": {
                    "a@x.com": {"at": NOW, "models": [LISTED[0].to_json()]},
                    "b@x.com": {"at": NOW, "models": [], "failures": 2},
                }
            },
        )

    def test_a_missing_or_damaged_file_is_an_empty_catalog(self) -> None:
        self.assertIsNone(ModelCatalog.load(self.path).models("a@x.com"))
        self.path.parent.mkdir(parents=True)
        for damaged in ("{not json", "[]", '{"accounts": []}', ""):
            with self.subTest(damaged):
                self.path.write_text(damaged, encoding="utf-8")
                self.assertIsNone(ModelCatalog.load(self.path).models("a@x.com"))

    def test_a_file_in_another_layout_is_an_empty_catalog(self) -> None:
        self.path.parent.mkdir(parents=True)
        old = {"at": NOW, "models": [LISTED[0].to_json()]}
        self.path.write_text(json.dumps(old), encoding="utf-8")
        self.assertIsNone(ModelCatalog.load(self.path).models("a@x.com"))

    def test_damaged_listings_are_dropped_one_by_one(self) -> None:
        good = {"at": NOW, "models": [LISTED[0].to_json()]}
        listings = {
            "good@x.com": good,
            "text@x.com": "nonsense",
            "no-time@x.com": {"models": [LISTED[0].to_json()]},
            "bool-time@x.com": {**good, "at": True},
            "no-models@x.com": {"at": NOW},
            "nothing@x.com": {"at": NOW, "models": []},
            "junk-models@x.com": {"at": NOW, "models": [{"id": 1, "name": "x"}, "y"]},
            "negative-count@x.com": {"at": NOW, "models": [], "failures": -1},
            "bool-count@x.com": {**good, "failures": True},
            "text-count@x.com": {**good, "failures": "2"},
            "unknown-flag@x.com": {"at": NOW, "models": [], "failed": True},
        }
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"accounts": listings}), encoding="utf-8")
        loaded = ModelCatalog.load(self.path)
        self.assertEqual(loaded.models("good@x.com"), (LISTED[0],))
        for name in listings:
            if name != "good@x.com":
                with self.subTest(name):
                    self.assertIsNone(loaded.models(name))

    def test_a_hand_edited_failure_count_still_gives_a_sane_wait(self) -> None:
        item = {"at": NOW, "models": [LISTED[0].to_json()], "failures": 10**9}
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"accounts": {"a@x.com": item}}), encoding="utf-8")
        loaded = ModelCatalog.load(self.path)
        self.assertEqual(loaded.models("a@x.com"), (LISTED[0],))
        self.assertFalse(loaded.needs_fetch("a@x.com", NOW + MAX_RETRY_AFTER_SECONDS - 1))
        self.assertTrue(loaded.needs_fetch("a@x.com", NOW + MAX_RETRY_AFTER_SECONDS))

    def test_one_bad_model_does_not_cost_the_rest(self) -> None:
        item = {"at": NOW, "models": [{"id": 1, "name": "x"}, LISTED[0].to_json()]}
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"accounts": {"a@x.com": item}}), encoding="utf-8")
        self.assertEqual(ModelCatalog.load(self.path).models("a@x.com"), (LISTED[0],))

    def test_a_catalog_that_cannot_be_written_does_not_raise(self) -> None:
        self.path.parent.write_text("a file where the directory should be", encoding="utf-8")
        catalog = ModelCatalog(path=self.path)
        catalog.record("a@x.com", LISTED, NOW)
        catalog.save()
        self.assertEqual(catalog.models("a@x.com"), tuple(LISTED))

    def test_saving_leaves_no_temporary_file_behind(self) -> None:
        catalog = ModelCatalog({"a@x.com": Listing(NOW, tuple(LISTED))}, self.path)
        catalog.save()
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["models.json"])


if __name__ == "__main__":
    unittest.main()
