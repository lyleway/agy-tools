"""The subscription and payment details each account keeps on this machine."""

from __future__ import annotations

import json
import os
import threading

from agylib.account_subscriptions import (
    MAX_CARD,
    MAX_CARD_DIGITS,
    MAX_PLAN,
    MAX_PRICE,
    Subscription,
    SubscriptionError,
    forget,
    load_subscriptions,
    set_subscription,
)
from tests.tmpdir import TempDirTestCase


class SubscriptionsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "subscriptions.json"

    def test_nothing_is_set_until_the_user_fills_it_in(self) -> None:
        self.assertEqual(load_subscriptions(self.path), {})

    def test_details_are_kept_per_account_and_saving_again_replaces_them(self) -> None:
        set_subscription(
            "a@x.com",
            plan="Google AI Pro (5 TB)",
            price="¥720",
            period="month",
            next_payment="2027-01-08",
            payment_card="招商银行 Visa 尾号 1234",
            path=self.path,
        )
        set_subscription("b@x.com", plan="Google AI Pro", path=self.path)
        saved = set_subscription(
            "a@x.com",
            plan=" Google AI Pro (5 TB) ",
            price=" JP¥720 ",
            period="year",
            next_payment=" 2027-01-05 ",
            payment_card=" xx ",
            path=self.path,
        )
        self.assertEqual(
            saved,
            Subscription("Google AI Pro (5 TB)", "JP¥720", "year", "2027-01-05", "xx"),
        )
        self.assertEqual(
            load_subscriptions(self.path),
            {
                "a@x.com": saved,
                "b@x.com": Subscription(plan="Google AI Pro"),
            },
        )

    def test_a_card_is_only_a_label_or_last_digits_and_a_full_number_is_refused(self) -> None:
        for card in ("xx", "招商银行 Visa 尾号 1234", "Amex ending 1234", "a" * MAX_CARD):
            with self.subTest(card):
                saved = set_subscription("a@x.com", payment_card=card, path=self.path)
                self.assertEqual(saved.payment_card, card)
        for card in ("4111111111111111", "1234 5678 9012 3456", "卡号 123456789"):
            with self.subTest(card), self.assertRaises(SubscriptionError) as caught:
                set_subscription("b@x.com", payment_card=card, path=self.path)
            self.assertIn("不要填完整卡号或安全码", str(caught.exception))
            self.assertNotIn("b@x.com", load_subscriptions(self.path))

    def test_clearing_every_field_removes_only_that_account(self) -> None:
        set_subscription("a@x.com", plan="Pro", price="¥720", period="month", path=self.path)
        set_subscription("b@x.com", plan="Ultra", next_payment="2027-01-08", path=self.path)
        saved = set_subscription("a@x.com", path=self.path)
        self.assertTrue(saved.empty)
        self.assertEqual(
            load_subscriptions(self.path),
            {"b@x.com": Subscription(plan="Ultra", next_payment="2027-01-08")},
        )

    def test_each_field_explains_what_it_accepts_and_saves_nothing_when_another_field_is_bad(
        self,
    ) -> None:
        set_subscription("a@x.com", plan="Pro", path=self.path)
        cases = [
            ({"plan": "x" * (MAX_PLAN + 1)}, f"最多 {MAX_PLAN} 个字"),
            ({"plan": "Pro\nUltra"}, "控制字符"),
            ({"price": "x" * (MAX_PRICE + 1)}, f"最多 {MAX_PRICE} 个字"),
            ({"price": "720\rx"}, "控制字符"),
            ({"period": "week"}, "按月或按年"),
            ({"next_payment": "2027/01/08"}, "YYYY-MM-DD"),
            ({"next_payment": "2027-02-30"}, "不是有效的日期"),
            ({"payment_card": "x" * (MAX_CARD + 1)}, f"最多 {MAX_CARD} 个字"),
            ({"payment_card": "1234\n5678"}, "控制字符"),
            ({"payment_card": "1" * (MAX_CARD_DIGITS + 1)}, "不要填完整卡号或安全码"),
        ]
        for changes, message in cases:
            with self.subTest(changes):
                with self.assertRaises(SubscriptionError) as caught:
                    set_subscription("a@x.com", path=self.path, **{"plan": "Changed", **changes})
                self.assertIn(message, str(caught.exception))
        self.assertEqual(load_subscriptions(self.path), {"a@x.com": Subscription(plan="Pro")})

    def test_forgetting_drops_only_that_account_and_writes_nothing_when_absent(self) -> None:
        set_subscription("a@x.com", plan="Pro", path=self.path)
        set_subscription("b@x.com", plan="Ultra", path=self.path)
        forget("a@x.com", self.path)
        self.assertEqual(load_subscriptions(self.path), {"b@x.com": Subscription(plan="Ultra")})
        self.path.unlink()
        forget("a@x.com", self.path)
        self.assertFalse(self.path.exists())

    def test_an_entry_that_is_not_valid_is_ignored(self) -> None:
        bad = {
            "short@x.com": {"plan": "x" * (MAX_PLAN + 1)},
            "date@x.com": {"next_payment": "2027-02-30"},
            "period@x.com": {"period": "week"},
            "number@x.com": {"price": 720},
            "empty@x.com": {},
            "list@x.com": ["Pro"],
            "good@x.com": {"plan": "Pro", "period": "month"},
        }
        self.path.write_text(json.dumps(bad), encoding="utf-8")
        self.assertEqual(
            load_subscriptions(self.path),
            {"good@x.com": Subscription(plan="Pro", period="month")},
        )

    def test_a_file_that_is_not_an_object_counts_as_nothing_set(self) -> None:
        for content in ("not json", "[1, 2]", "7", ""):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                self.assertEqual(load_subscriptions(self.path), {})

    def test_edits_made_at_the_same_time_are_all_kept(self) -> None:
        emails = [f"{n}@x.com" for n in range(12)]
        editors = [
            threading.Thread(
                target=set_subscription,
                kwargs={"email": email, "plan": f"plan {n}", "path": self.path},
            )
            for n, email in enumerate(emails)
        ]
        for editor in editors:
            editor.start()
        for editor in editors:
            editor.join()
        self.assertEqual(
            load_subscriptions(self.path),
            {email: Subscription(plan=f"plan {n}") for n, email in enumerate(emails)},
        )

    def test_a_place_that_cannot_be_written_is_reported_not_raised_raw(self) -> None:
        blocker = self.tmp / "not-a-directory"
        blocker.write_text("", encoding="utf-8")
        with self.assertRaises(SubscriptionError) as caught:
            set_subscription("a@x.com", plan="Pro", path=blocker / "subscriptions.json")
        self.assertIn("没能保存", str(caught.exception))

    def test_the_file_is_readable_only_by_its_owner_where_the_system_allows_it(self) -> None:
        if os.name == "nt":
            self.skipTest("Windows ACLs carry the file permissions")
        set_subscription("a@x.com", plan="Pro", path=self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
