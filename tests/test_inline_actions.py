"""What `/swap` and `/weight` do: the checks made at once, and the request left behind."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from agylib import inline_actions
from agylib.account_aliases import set_alias
from agylib.account_weights import DEFAULT_WEIGHT, load_weights
from agylib.accounts import BACKUP_SERVICE
from agylib.catalog import Model
from agylib.events import SwapRequest, parse_session_event
from agylib.inline_accounts import Roster
from agylib.inline_actions import Session, swap, weight
from agylib.quota import AccountQuota, Bucket
from tests.inline_env import A, B, C, InlineTestCase
from tests.quota_figures import ok

FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")
NEON = Model("gemini-4-neon-high", "Gemini 4 Neon (High)")


class SwapTest(InlineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.events = self.tmp / "events.jsonl"
        self.session = Session("conv-1", FLASH.id, A, self.events, one_shot=False)
        self.roster_reads = 0

    def load(self) -> Roster:
        self.roster_reads += 1
        return self.roster()

    def swap(self, target: str, session: Session | None = None) -> str:
        return swap(session or self.session, self.load, target)

    def requests(self) -> list[SwapRequest]:
        lines = self.events.read_text(encoding="utf-8").splitlines() if self.events.exists() else []
        found = [parse_session_event(line) for line in lines]
        assert all(isinstance(request, SwapRequest) for request in found)
        return [request for request in found if isinstance(request, SwapRequest)]

    def test_an_account_named_by_number_is_asked_for(self) -> None:
        reply = self.swap("2")
        self.assertIn(B, reply)
        self.assertEqual(self.requests(), [SwapRequest("conv-1", FLASH.id, B)])

    def test_an_account_named_by_part_of_its_email_is_asked_for(self) -> None:
        self.swap("c@")
        self.assertEqual(self.requests()[0].target, C)

    def test_an_account_named_by_its_alias_is_asked_for(self) -> None:
        set_alias(C, "work", self.aliases_file)
        self.swap("Work")
        self.assertEqual(self.requests()[0].target, C)

    def test_no_name_leaves_the_choice_to_the_supervisor(self) -> None:
        reply = self.swap("")
        self.assertIn("额度最合适", reply)
        self.assertEqual(self.requests(), [SwapRequest("conv-1", FLASH.id, "")])

    def test_each_request_is_one_line_after_the_others(self) -> None:
        self.swap("2")
        self.swap("3")
        self.assertEqual([request.target for request in self.requests()], [B, C])

    def test_a_session_nobody_supervises_is_only_told_why_and_nothing_is_read(self) -> None:
        reply = self.swap("2", replace(self.session, events_file=None))
        self.assertIn("没有受 agy管家 监管", reply)
        self.assertIn("agy --conversation=conv-1", reply)
        self.assertEqual((self.roster_reads, self.events.exists()), (0, False))

    def test_a_one_shot_session_is_not_offered_a_swap(self) -> None:
        reply = self.swap("2", replace(self.session, events_file=None, one_shot=True))
        self.assertIn("一次性运行", reply)

    def test_without_the_conversation_there_is_nothing_to_reopen(self) -> None:
        reply = self.swap("2", replace(self.session, conversation_id=""))
        self.assertIn("没能找到当前对话的记录", reply)
        self.assertFalse(self.events.exists())

    def test_a_name_that_fits_nothing_or_several_accounts_asks_nothing(self) -> None:
        self.assertIn("没有找到「nobody」", self.swap("nobody"))
        self.assertIn("有几个账号都对得上", self.swap("@x.com"))
        self.assertIn("没有找到「9」", self.swap("9"))
        self.assertFalse(self.events.exists())

    def test_the_account_the_session_is_on_is_not_asked_for(self) -> None:
        self.assertIn("已经在用", self.swap("1"))
        self.assertFalse(self.events.exists())

    def test_an_account_without_a_login_cannot_be_moved_to(self) -> None:
        self.keychain.delete(BACKUP_SERVICE, C)
        self.assertIn("没有保存登录", self.swap("3"))
        self.assertFalse(self.events.exists())

    def test_an_account_that_lacks_the_sessions_model_cannot_be_moved_to(self) -> None:
        self.put_models(A, [FLASH])
        self.put_models(B, [NEON])
        reply = self.swap("2")
        self.assertIn("用不了这个会话的模型", reply)
        self.assertIn(FLASH.name, reply)
        self.assertFalse(self.events.exists())

    def test_an_account_whose_models_are_unknown_is_not_taken_for_one_that_lacks_it(self) -> None:
        self.put_models(A, [FLASH])
        reply = self.swap("2")
        self.assertIn("还不知道", reply)
        self.assertFalse(self.events.exists())

    def test_an_account_that_has_the_model_is_asked_for(self) -> None:
        self.put_models(A, [FLASH])
        self.put_models(B, [FLASH, NEON])
        self.swap("2")
        self.assertEqual(len(self.requests()), 1)

    def test_an_account_whose_quota_shows_used_up_is_asked_for_with_a_warning(self) -> None:
        self.put_quota(B, ok(gw=0))
        reply = self.swap("2")
        self.assertIn("额度显示已经用完", reply)
        self.assertIn("Gemini 每周", reply)
        self.assertEqual(len(self.requests()), 1)

    def test_the_warning_looks_at_the_family_of_the_sessions_model(self) -> None:
        self.put_quota(B, ok(gw=0, g5=100, cw=100, c5=100))
        claude = replace(self.session, model_name="claude-sonnet-5-high")
        self.assertNotIn("用完", self.swap("2", claude))

    def test_old_figures_raise_no_warning(self) -> None:
        self.put_quota(B, ok(gw=0), at=self.NOW - 1000)
        self.put_quota(B, AccountQuota("timeout"), at=self.NOW)
        self.assertNotIn("用完", self.swap("2"))

    def test_a_bucket_with_no_figure_raises_no_warning(self) -> None:
        self.put_quota(B, AccountQuota("ok", {"gw": Bucket(-1)}))
        self.assertNotIn("用完", self.swap("2"))

    def test_a_window_whose_reset_passed_raises_no_warning(self) -> None:
        self.put_quota(B, AccountQuota("ok", {"gw": Bucket(0, "1970-01-01T00:00:10Z")}))
        with mock.patch.object(inline_actions, "time") as clock:
            clock.time.return_value = self.NOW
            reply = self.swap("2")
        self.assertNotIn("用完", reply)

    def test_an_automatic_choice_needs_to_know_the_account_of_the_session(self) -> None:
        reply = self.swap("", replace(self.session, account=""))
        self.assertIn("没能确认这个会话用的是哪个账号", reply)
        self.assertFalse(self.events.exists())

    def test_an_automatic_choice_needs_a_group_to_choose_in(self) -> None:
        self.put_groups({B: "Pro", C: "Pro"})
        self.assertIn("还没有加入轮换分组", self.swap(""))
        self.assertFalse(self.events.exists())

    def test_an_automatic_choice_needs_another_account_in_the_group(self) -> None:
        self.put_groups({A: "Solo", B: "Pro", C: "Pro"})
        self.assertIn("「Solo」里没有其它账号可换", self.swap(""))
        self.assertFalse(self.events.exists())

    def test_an_automatic_choice_is_refused_when_no_peer_supports_the_sessions_model(self) -> None:
        self.put_groups({A: "Pro", B: "Pro", C: "Pro"})
        self.put_models(A, [FLASH])
        self.put_models(B, [NEON])
        self.put_models(C, [NEON])
        reply = self.swap("")
        self.assertIn("没有其它账号支持", reply)
        self.assertIn(FLASH.name, reply)
        self.assertFalse(self.events.exists())

    def test_naming_an_account_outside_the_group_is_allowed(self) -> None:
        self.put_groups({A: "Solo", B: "Pro", C: "Pro"})
        self.swap("2")
        self.assertEqual(self.requests()[0].target, B)

    def test_a_request_that_cannot_be_left_is_reported(self) -> None:
        gone = replace(self.session, events_file=self.tmp / "missing-dir" / "events.jsonl")
        self.assertIn("没能把换号请求交给", self.swap("2", gone))


class WeightTest(InlineTestCase):
    def set(self, target: str, typed: str, weights_file: Path | None = None) -> str:
        return weight(self.roster(), target, typed, weights_file or self.weights_file)

    def test_the_weight_is_stored_for_the_account_named(self) -> None:
        reply = self.set("2", "80")
        self.assertIn(B, reply)
        self.assertIn("80", reply)
        self.assertEqual(load_weights(self.weights_file), {B: 80})

    def test_the_account_can_be_named_by_its_alias(self) -> None:
        set_alias(C, "work", self.aliases_file)
        self.set("work", "90")
        self.assertEqual(load_weights(self.weights_file), {C: 90})

    def test_the_default_weight_clears_the_choice_and_says_so(self) -> None:
        self.set("2", "80")
        reply = self.set(B, str(DEFAULT_WEIGHT))
        self.assertIn("（默认值）", reply)
        self.assertEqual(load_weights(self.weights_file), {})

    def test_a_weight_outside_the_range_is_refused_and_nothing_is_stored(self) -> None:
        for typed in ("0", "101", "-5"):
            with self.subTest(typed=typed):
                self.assertIn("权重要在 1 到 100 之间", self.set("2", typed))
        self.assertEqual(load_weights(self.weights_file), {})

    def test_what_is_no_number_is_told_how_to_be_written(self) -> None:
        for typed in ("high", "", "1.5", "--5", "50%", "1_0", "５０"):
            with self.subTest(typed=typed):
                self.assertIn("写法不对", self.set("2", typed))
        self.assertEqual(load_weights(self.weights_file), {})

    def test_an_account_that_fits_nothing_or_several_is_not_weighed(self) -> None:
        self.assertIn("没有找到「nobody」", self.set("nobody", "80"))
        self.assertIn("有几个账号都对得上", self.set("@x.com", "80"))
        self.assertEqual(load_weights(self.weights_file), {})


if __name__ == "__main__":
    unittest.main()
