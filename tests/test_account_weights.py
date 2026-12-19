"""The weights that say which account automatic switching prefers."""

from __future__ import annotations

import json
import threading

from agylib.account_weights import (
    DEFAULT_WEIGHT,
    MAX_WEIGHT,
    MIN_WEIGHT,
    WeightError,
    forget,
    load_weights,
    set_weight,
)
from tests.tmpdir import TempDirTestCase


class WeightsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "weights.json"

    def test_nothing_is_set_until_the_user_sets_it(self) -> None:
        self.assertEqual(load_weights(self.path), {})

    def test_a_weight_is_kept_per_account_and_setting_again_replaces_it(self) -> None:
        set_weight("a@x.com", 80, self.path)
        set_weight("b@x.com", 10, self.path)
        set_weight("a@x.com", 90, self.path)
        self.assertEqual(load_weights(self.path), {"a@x.com": 90, "b@x.com": 10})

    def test_setting_a_weight_says_what_was_set(self) -> None:
        self.assertEqual(set_weight("a@x.com", 70, self.path), 70)

    def test_the_default_weight_is_kept_as_no_entry_at_all(self) -> None:
        set_weight("a@x.com", 80, self.path)
        set_weight("a@x.com", DEFAULT_WEIGHT, self.path)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {})

    def test_both_ends_of_the_range_are_allowed(self) -> None:
        set_weight("low@x.com", MIN_WEIGHT, self.path)
        set_weight("high@x.com", MAX_WEIGHT, self.path)
        self.assertEqual(load_weights(self.path), {"low@x.com": 1, "high@x.com": 100})

    def test_a_weight_outside_the_range_is_refused_and_changes_nothing(self) -> None:
        set_weight("a@x.com", 80, self.path)
        for weight in (0, -5, 101):
            with self.subTest(weight), self.assertRaises(WeightError) as caught:
                set_weight("a@x.com", weight, self.path)
            self.assertIn("1 到 100", str(caught.exception))
            self.assertIn("轮换分组", str(caught.exception))
        self.assertEqual(load_weights(self.path), {"a@x.com": 80})

    def test_forgetting_drops_only_that_account(self) -> None:
        set_weight("a@x.com", 80, self.path)
        set_weight("b@x.com", 10, self.path)
        forget("a@x.com", self.path)
        self.assertEqual(load_weights(self.path), {"b@x.com": 10})

    def test_forgetting_an_account_without_a_weight_writes_nothing(self) -> None:
        forget("a@x.com", self.path)
        self.assertFalse(self.path.exists())

    def test_an_entry_that_is_no_weight_counts_as_not_set(self) -> None:
        bad = {
            "zero@x.com": 0,
            "over@x.com": 101,
            "text@x.com": "80",
            "flag@x.com": True,
            "fraction@x.com": 70.5,
            "none@x.com": None,
            "good@x.com": 70,
        }
        self.path.write_text(json.dumps(bad), encoding="utf-8")
        self.assertEqual(load_weights(self.path), {"good@x.com": 70})

    def test_a_file_that_is_no_weights_object_counts_as_nothing_set(self) -> None:
        for content in ("not json", "[1, 2]", "7", ""):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                self.assertEqual(load_weights(self.path), {})

    def test_edits_made_at_the_same_time_are_all_kept(self) -> None:
        emails = [f"{n}@x.com" for n in range(12)]
        editors = [
            threading.Thread(target=set_weight, args=(email, n + 1, self.path))
            for n, email in enumerate(emails)
        ]
        for editor in editors:
            editor.start()
        for editor in editors:
            editor.join()
        self.assertEqual(load_weights(self.path), {email: n + 1 for n, email in enumerate(emails)})

    def test_a_place_that_cannot_be_written_is_reported_not_raised_raw(self) -> None:
        blocker = self.tmp / "not-a-directory"
        blocker.write_text("", encoding="utf-8")
        with self.assertRaises(WeightError) as caught:
            set_weight("a@x.com", 80, blocker / "weights.json")
        self.assertIn("没能保存", str(caught.exception))
