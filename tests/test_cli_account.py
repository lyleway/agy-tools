"""agy-use: the account it switches to is named by an e-mail, an alias or a Gmail name."""

from __future__ import annotations

import contextlib
import io
import unittest
from collections.abc import Iterator
from unittest import mock

from agylib import cli_account, cli_quota


class FakeStore:
    def __init__(self, current: str) -> None:
        self.current = current
        self.activated: list[str] = []

    def current_email(self) -> str:
        return self.current

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        yield

    def activate(self, email: str) -> None:
        self.activated.append(email)


class UseTest(unittest.TestCase):
    def use(self, target: str, aliases: dict[str, str]) -> list[str]:
        store = FakeStore("current@x.com")
        with (
            mock.patch.object(cli_account, "AccountStore", return_value=store),
            mock.patch.object(cli_account, "load_aliases", return_value=aliases),
            mock.patch.object(cli_quota, "main", return_value=0),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli_account.use_main([target]), 0)
        return store.activated

    def test_an_alias_switches_to_its_account(self) -> None:
        self.assertEqual(self.use("Work", {"work@corp.com": "work"}), ["work@corp.com"])

    def test_an_alias_wins_over_the_gmail_address_of_the_same_word(self) -> None:
        self.assertEqual(self.use("alice", {"other@x.com": "alice"}), ["other@x.com"])

    def test_a_bare_name_that_is_no_alias_is_taken_for_a_gmail_address(self) -> None:
        self.assertEqual(self.use("alice", {"other@x.com": "work"}), ["alice@gmail.com"])

    def test_a_full_address_is_used_as_it_is(self) -> None:
        self.assertEqual(self.use("a@corp.com", {"b@corp.com": "a"}), ["a@corp.com"])


if __name__ == "__main__":
    unittest.main()
