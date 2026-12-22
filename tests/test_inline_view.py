"""What the in-session commands say and how the account list is laid out."""

from __future__ import annotations

import re
import unittest

from agylib import inline_view as view
from agylib.account_aliases import set_alias
from agylib.accounts import BACKUP_SERVICE
from agylib.inline_accounts import Ambiguous
from agylib.quota import AccountQuota, Bucket
from agylib.render import display_width
from agylib.selection import Family
from tests.inline_env import A, B, C, InlineTestCase
from tests.quota_figures import ok
from tests.support import ACCOUNTS

_STYLE = re.compile(r"\033\[[0-9;]*m")
_COLOURS = ("\033[32m", "\033[33m", "\033[31m", "\033[1;31m")


def plain(text: str) -> str:
    return _STYLE.sub("", text)


class AccountListTest(InlineTestCase):
    def listing(self, current: str = A, family: Family | None = "gemini") -> list[str]:
        return view.accounts(self.roster(), current, family).splitlines()

    def rows(self, current: str = A, family: Family | None = "gemini") -> list[str]:
        """The account lines only: the heading and the note on the age of the figures left out."""
        return self.listing(current, family)[1 : 1 + len(ACCOUNTS)]

    def test_each_account_has_a_numbered_line_and_the_current_one_is_marked(self) -> None:
        self.assertIn("账号", plain(self.listing()[0]))
        rows = [plain(line) for line in self.rows(current=B)]
        for number, (row, email) in enumerate(zip(rows, (A, B, C), strict=True), 1):
            self.assertRegex(row, rf"^\s*{number}\s")
            self.assertIn(email, row)
            self.assertEqual("●" in row, email == B)

    def test_the_quota_shown_is_that_of_the_family_the_session_draws_on(self) -> None:
        self.put_quota(A, ok(gw=40, g5=75, cw=10, c5=20))
        gemini = plain(self.rows(family="gemini")[0])
        claude = plain(self.rows(family="claude")[0])
        self.assertIn("75%", gemini)
        self.assertIn("40%", gemini)
        self.assertIn("20%", claude)
        self.assertIn("10%", claude)
        self.assertNotIn("75%", claude)
        # A model of no family known to us is shown as Gemini, the default of the list.
        self.assertEqual(self.listing(family=None), self.listing(family="gemini"))

    def test_weight_group_and_missing_group_are_shown(self) -> None:
        self.put_groups({A: "Pro", B: "Pro"})
        rows = [plain(line) for line in self.rows()]
        self.assertTrue(all("权重 50" in row for row in rows))
        self.assertTrue(rows[0].endswith("Pro"))
        self.assertTrue(rows[2].endswith("未分组"))

    def test_an_alias_is_shown_at_the_end_of_its_accounts_line_only(self) -> None:
        set_alias(B, "work", self.aliases_file)
        first, second, third = [plain(line) for line in self.rows()]
        self.assertTrue(second.endswith("别名 work"))
        self.assertNotIn("别名", first + third)

    def test_the_columns_line_up_whatever_the_width_of_the_text_in_them(self) -> None:
        self.put_quota(A, ok(gw=5, g5=100))
        self.put_quota(B, AccountQuota("ineligible"))
        rows = [plain(line) for line in self.rows()]
        before_weight = [display_width(row[: row.index("权重")]) for row in rows]
        self.assertEqual(len(set(before_weight)), 1)

    def test_what_is_not_known_is_said_instead_of_shown_as_a_figure(self) -> None:
        self.keychain.delete(BACKUP_SERVICE, C)
        self.put_quota(B, AccountQuota("timeout"))
        unknown, failed, no_login = [plain(line) for line in self.rows()]
        self.assertIn("还没有查过额度", unknown)
        self.assertIn("额度没查到", failed)
        self.assertIn("没有保存登录", no_login)

    def test_an_account_that_cannot_be_used_says_why(self) -> None:
        self.put_quota(A, AccountQuota("ineligible"))
        self.put_quota(B, AccountQuota("unsupported_region"))
        first, second, _ = [plain(line) for line in self.rows()]
        self.assertIn("暂无使用资格", first)
        self.assertIn("所在地区暂不支持", second)

    def test_a_window_the_plan_lacks_is_a_dash(self) -> None:
        self.put_quota(A, AccountQuota("ok", {"gw": Bucket(60)}))
        row = plain(self.rows()[0])
        self.assertIn("5h —", row)
        self.assertIn("60%", row)

    def test_old_figures_are_not_colour_coded(self) -> None:
        # A colour would claim a state that may have ended since.
        self.put_quota(A, ok(gw=0, g5=0), at=self.NOW - 1000)
        self.put_quota(A, AccountQuota("timeout"), at=self.NOW)
        self.put_quota(B, ok(gw=0, g5=0))
        stale, fresh, _ = self.rows(current="")
        self.assertFalse(any(code in stale for code in _COLOURS))
        self.assertTrue(any(code in fresh for code in _COLOURS))
        self.assertIn("0%", plain(stale))

    def test_how_old_the_figures_are_is_said(self) -> None:
        self.put_quota(A, ok(), at=self.NOW - 30)
        self.assertIn("不到 2 分钟前", plain(self.listing()[-1]))
        self.put_quota(B, ok(), at=self.NOW - 600)
        self.assertIn("10 分钟前", plain(self.listing()[-1]))
        self.put_quota(C, ok(), at=self.NOW - 3 * 3600)
        self.assertIn("3 小时前", plain(self.listing()[-1]))

    def test_an_ambiguous_name_lists_what_it_could_be(self) -> None:
        reply = plain(view.ambiguous(Ambiguous(self.roster().rows[:2])))
        self.assertIn(f"{A}、{B}", reply)

    def test_without_accounts_the_user_is_told_where_to_add_them(self) -> None:
        self.accounts_file.write_text("", encoding="utf-8")
        listing = plain(view.accounts(self.roster(), "", "gemini"))
        self.assertIn("还没有添加账号", listing)


class RepliesTest(unittest.TestCase):
    def test_a_started_swap_names_the_account_or_says_the_best_is_chosen(self) -> None:
        self.assertIn(B, plain(view.swap_started(B)))
        self.assertIn("额度最合适", plain(view.swap_started(None)))

    def test_a_started_swap_does_not_promise_success_before_the_supervisor_moves(self) -> None:
        reply = plain(view.swap_started(B))
        self.assertIn("正在尝试", reply)
        self.assertIn("换不成功会留在当前账号并通知你", reply)
        self.assertFalse(reply.startswith("✓"))

    def test_a_warning_comes_with_the_swap(self) -> None:
        reply = plain(view.swap_started(B, "额度显示已经用完"))
        self.assertEqual(len(reply.splitlines()), 2)
        self.assertIn("额度显示已经用完", reply.splitlines()[1])

    def test_a_weight_set_says_when_it_is_the_default(self) -> None:
        self.assertIn("（默认值）", plain(view.weight_set(A, 50, 50)))
        self.assertNotIn("默认", plain(view.weight_set(A, 80, 50)).splitlines()[0])
        self.assertIn("80", plain(view.weight_set(A, 80, 50)))

    def test_a_session_left_unsupervised_is_told_how_to_get_supervision(self) -> None:
        reply = plain(view.unsupervised("conv-1", one_shot=False))
        self.assertIn("agy --conversation=conv-1", reply)
        self.assertIn("没有受 agy管家 监管", reply)

    def test_without_a_conversation_the_hint_is_to_start_agy(self) -> None:
        self.assertIn("`agy`", view.resume_hint(""))

    def test_a_one_shot_session_is_not_told_to_reopen_it(self) -> None:
        reply = plain(view.unsupervised("conv-1", one_shot=True))
        self.assertIn("一次性运行", reply)
        self.assertNotIn("conversation", reply)

    def test_the_help_lists_every_command(self) -> None:
        text = plain(view.help_text())
        for command in ("/swap", "/swap auto", "/weight", "/doctor", "/stats"):
            self.assertIn(command, text)

    def test_every_refusal_is_marked_as_one(self) -> None:
        for reply in (view.refusal("x"), view.misused("/doctor")):
            self.assertTrue(plain(reply).startswith("✗"))


if __name__ == "__main__":
    unittest.main()
