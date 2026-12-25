"""`agy-core subscription`: look at and change an account's subscription and payment details."""

from __future__ import annotations

import unittest
from collections.abc import Mapping

from agylib.account_subscriptions import Subscription, load_subscriptions
from tests.core_command import A, B, CoreCommandTest

DETAILS: dict[str, str] = {
    "plan": "Google AI Pro (5 TB)",
    "price": "¥720",
    "period": "month",
    "next_payment": "2027-01-08",
    "payment_card": "招商银行 Visa 尾号 1234",
}
SAVED = Subscription(
    "Google AI Pro (5 TB)",
    "¥720",
    "month",
    "2027-01-08",
    "招商银行 Visa 尾号 1234",
)


class SubscriptionCommandTest(CoreCommandTest):
    def stored(self) -> dict[str, Subscription]:
        return load_subscriptions(self.env.account_subscriptions_file)

    def subscriptions_listed(self) -> list[object]:
        listed = self.result("accounts")["accounts"]
        assert isinstance(listed, list)
        accounts: list[Mapping[str, object]] = listed
        return [item.get("subscription") for item in accounts]

    def set_details(self) -> dict[str, object]:
        return self.result(
            "subscription",
            A,
            "--plan=Google AI Pro (5 TB)",
            "--price=¥720",
            "--period=month",
            "--next-payment=2027-01-08",
            "--payment-card=招商银行 Visa 尾号 1234",
        )

    def test_an_account_has_no_subscription_details_until_filled_in(self) -> None:
        self.assertEqual(self.result("subscription", A), {"subscription": None})
        self.assertEqual(self.stored(), {})

    def test_setting_and_reporting_returns_what_is_kept(self) -> None:
        self.assertEqual(self.set_details(), {"subscription": DETAILS})
        self.assertEqual(self.result("subscription", A), {"subscription": DETAILS})
        self.assertEqual(self.stored(), {A: SAVED})

    def test_giving_some_fields_keeps_the_others_and_an_empty_one_clears_it(self) -> None:
        self.set_details()
        self.assertEqual(
            self.result("subscription", A, "--price=JP¥720"),
            {"subscription": {**DETAILS, "price": "JP¥720"}},
        )
        self.assertEqual(
            self.result("subscription", A, "--payment-card="),
            {"subscription": {**DETAILS, "price": "JP¥720", "payment_card": ""}},
        )

    def test_clear_takes_all_details_away_and_does_not_mix_with_fields(self) -> None:
        self.set_details()
        self.assertEqual(self.result("subscription", A, "--clear"), {"subscription": None})
        self.assertEqual(self.stored(), {})
        code, out, _ = self.run_command("subscription", A, "--clear", "--plan=Pro")
        self.assertEqual(code, 1)
        self.assertIn("--clear", str(self.lines(out)[0]["error"]))

    def test_a_field_that_starts_like_an_option_is_still_the_value_after_the_equals_sign(
        self,
    ) -> None:
        self.assertEqual(
            self.result("subscription", A, "--plan=-Pro"),
            {"subscription": {**dict.fromkeys(DETAILS, ""), "plan": "-Pro"}},
        )

    def test_a_refused_detail_is_explained_and_changes_nothing(self) -> None:
        self.set_details()
        for flag, message in (
            ("--next-payment=2027-02-30", "不是有效的日期"),
            ("--payment-card=4111111111111111", "不要填完整卡号或安全码"),
            ("--period=week", "month or year"),
        ):
            with self.subTest(flag):
                if flag == "--period=week":
                    with self.assertRaises(SystemExit) as ended:
                        self.run_command("subscription", A, flag)
                    self.assertEqual(ended.exception.code, 2)
                    continue
                code, out, _ = self.run_command("subscription", A, flag)
                self.assertEqual(code, 1)
                self.assertIn(message, str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored()[A], SAVED)

    def test_an_account_that_is_not_listed_is_an_error_and_gets_no_details(self) -> None:
        code, out, _ = self.run_command("subscription", "nobody@x.com", "--plan=Pro")
        self.assertEqual(code, 1)
        self.assertIn("不在账号列表", str(self.lines(out)[0]["error"]))
        self.assertEqual(self.stored(), {})

    def test_the_accounts_the_app_lists_carry_their_subscription_details(self) -> None:
        self.set_details()
        self.result("subscription", B, "--plan=Google AI Pro")
        self.assertEqual(
            self.subscriptions_listed(),
            [
                DETAILS,
                {**dict.fromkeys(DETAILS, ""), "plan": "Google AI Pro"},
                None,
            ],
        )

    def test_removing_an_account_forgets_its_subscription_details(self) -> None:
        self.set_details()
        self.result("subscription", B, "--plan=Google AI Pro")
        self.result("remove", A)
        self.assertEqual(list(self.stored()), [B])


if __name__ == "__main__":
    unittest.main()
