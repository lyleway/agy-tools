"""Account choice, login confirmation and slot hand-back for a session start."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

from agylib import launch
from agylib.accounts import AccountStore
from agylib.catalog import Model, ModelCatalog
from agylib.launch import (
    Anchor,
    LaunchError,
    auto_group,
    choose_account,
    put_back,
    wait_authenticated,
)
from agylib.quota import AccountQuota, Bucket
from agylib.rotation_groups import RotationGroups
from agylib.token_slot import format_file_slot
from tests.quota_figures import with_resets
from tests.support import ACCOUNTS, FakeKeychain, make_token, seed_store

A, B, C = ACCOUNTS


def quota(**pct: int) -> AccountQuota:
    return AccountQuota("ok", {key: Bucket(value) for key, value in pct.items()})


PRO = "auto:Pro"


class AutoGroupTest(unittest.TestCase):
    def test_the_group_is_what_follows_the_prefix(self) -> None:
        self.assertEqual(auto_group("auto:Pro"), "Pro")
        self.assertEqual(auto_group("auto:个人 号:2"), "个人 号:2")

    def test_an_account_is_not_an_automatic_session(self) -> None:
        for spec in (A, "", "auto", "automatic:Pro", " auto:Pro"):
            self.assertIsNone(auto_group(spec), spec)


class ChooseAccountTest(unittest.TestCase):
    # A and B rotate between themselves; C is in no group.
    groups = RotationGroups({"Pro": (A, B)}, (C,))

    def test_a_named_account_is_used_as_is_even_outside_every_group(self) -> None:
        self.assertEqual(choose_account(C, "", ACCOUNTS, self.groups, {}, ModelCatalog(), {}), C)

    def test_unknown_account_is_refused(self) -> None:
        with self.assertRaises(LaunchError):
            choose_account("nobody@x.com", "", ACCOUNTS, self.groups, {}, ModelCatalog(), {})

    def test_auto_takes_the_group_account_with_most_quota_for_the_model(self) -> None:
        known = {
            A: quota(gw=90, g5=90, cw=10, c5=10),
            B: quota(gw=30, g5=30, cw=80, c5=80),
            C: quota(gw=100, g5=100, cw=100, c5=100),
        }
        self.assertEqual(
            choose_account(
                PRO, "gemini-3.8-flash-high", ACCOUNTS, self.groups, known, ModelCatalog(), {}
            ),
            A,
        )
        self.assertEqual(
            choose_account(
                PRO, "claude-sonnet-4-6", ACCOUNTS, self.groups, known, ModelCatalog(), {}
            ),
            B,
        )

    def test_auto_prefers_the_account_weighed_more_over_the_one_with_more_quota(self) -> None:
        known = {A: quota(gw=90, g5=90), B: quota(gw=30, g5=30)}
        chosen = choose_account(PRO, "", ACCOUNTS, self.groups, known, ModelCatalog(), {B: 80})
        self.assertEqual(chosen, B)

    def test_auto_prefers_the_group_account_whose_quota_expires_soonest(self) -> None:
        now = 1_800_000_000.0
        known = {
            A: with_resets(now, gw=(40, 1.0)),
            B: with_resets(now, gw=(90, 72.0)),
        }
        with mock.patch.object(launch, "time") as clock:
            clock.time.return_value = now
            chosen = choose_account(PRO, "", ACCOUNTS, self.groups, known, ModelCatalog(), {})
        self.assertEqual(chosen, A)

    def test_auto_counts_a_window_whose_reset_passed_as_full(self) -> None:
        now = 1_800_000_000.0
        known = {
            A: with_resets(now, gw=(50, 0.6), g5=(0, -0.25)),
            B: with_resets(now, gw=(90, 72.0), g5=(100, 4.0)),
        }
        with mock.patch.object(launch, "time") as clock:
            clock.time.return_value = now
            chosen = choose_account(PRO, "", ACCOUNTS, self.groups, known, ModelCatalog(), {})
        self.assertEqual(chosen, A)

    def test_auto_without_any_quota_data_takes_the_first_group_account(self) -> None:
        self.assertEqual(choose_account(PRO, "", ACCOUNTS, self.groups, {}, ModelCatalog(), {}), A)

    def test_auto_still_starts_when_every_group_account_is_known_refused(self) -> None:
        # The refusal may have lifted since: agy gets to judge the first account instead of the
        # start failing here for want of a candidate.
        known = {A: AccountQuota("ineligible"), B: AccountQuota("ineligible")}
        chosen = choose_account(PRO, "", ACCOUNTS, self.groups, known, ModelCatalog(), {})
        self.assertEqual(chosen, A)

    def test_auto_only_looks_inside_the_group_it_was_asked_for(self) -> None:
        accounts = [*ACCOUNTS, "d@x.com"]
        groups = RotationGroups({"Pro": (A, B), "Free": (C, "d@x.com")})
        known = {
            A: quota(gw=100, g5=100),
            B: quota(gw=100, g5=100),
            C: quota(gw=10, g5=10),
            "d@x.com": quota(gw=50, g5=50),
        }
        catalog = ModelCatalog()
        chosen = choose_account("auto:Free", "gemini-x", accounts, groups, known, catalog, {})
        self.assertEqual(chosen, "d@x.com")

    def test_auto_needs_two_accounts_in_the_group(self) -> None:
        alone = RotationGroups({"Pro": (A, B), "Solo": (C,)})
        for spec in ("auto:Solo", "auto:Nowhere"):
            with self.subTest(spec=spec), self.assertRaises(LaunchError) as caught:
                choose_account(spec, "", ACCOUNTS, alone, {}, ModelCatalog(), {})
            self.assertIn(f"分组「{spec.removeprefix('auto:')}」", str(caught.exception))


def catalog_of(**lists: str) -> ModelCatalog:
    """A catalog in which the account named `a`, `b`, ... lists the given model ids."""
    catalog = ModelCatalog()
    for name, ids in lists.items():
        catalog.record(f"{name}@x.com", [Model(i, f"Name of {i}") for i in ids.split()], 0.0)
    return catalog


class ChooseAccountForModelTest(unittest.TestCase):
    groups = RotationGroups({"Pro": (A, B)}, (C,))
    known: ClassVar[dict[str, AccountQuota]] = {
        A: quota(gw=90, g5=90, cw=90, c5=90),
        B: quota(gw=40, g5=40, cw=40, c5=40),
        C: quota(gw=100, g5=100, cw=100, c5=100),
    }

    def choose(self, spec: str, model: str, catalog: ModelCatalog) -> str:
        return choose_account(spec, model, ACCOUNTS, self.groups, self.known, catalog, {})

    def test_auto_skips_group_accounts_that_do_not_list_the_model(self) -> None:
        catalog = catalog_of(a="old-model", b="new-model old-model", c="new-model")
        # A has the most quota but cannot run the model, C is in no group.
        self.assertEqual(self.choose(PRO, "new-model", catalog), B)
        self.assertEqual(self.choose(PRO, "old-model", catalog), A)

    def test_auto_leaves_out_an_account_whose_list_is_not_known_yet(self) -> None:
        self.assertEqual(self.choose(PRO, "new-model", catalog_of(b="new-model")), B)

    def test_auto_says_which_model_nobody_in_the_group_offers(self) -> None:
        with self.assertRaises(LaunchError) as caught:
            self.choose(PRO, "new-model", catalog_of(a="old-model", b="old-model", c="new-model"))
        self.assertIn("Name of new-model", str(caught.exception))
        self.assertIn("分组「Pro」", str(caught.exception))

    def test_a_model_no_account_lists_does_not_restrict_the_choice(self) -> None:
        # Nothing says the model is unavailable: that may just be a list not read yet.
        self.assertEqual(self.choose(PRO, "mystery", catalog_of(a="old-model")), A)
        self.assertEqual(self.choose(PRO, "mystery", ModelCatalog()), A)

    def test_a_named_account_must_list_the_model_when_its_list_is_known(self) -> None:
        catalog = catalog_of(a="old-model", b="new-model")
        self.assertEqual(self.choose(B, "new-model", catalog), B)
        with self.assertRaises(LaunchError) as caught:
            self.choose(A, "new-model", catalog)
        self.assertIn("Name of new-model", str(caught.exception))

    def test_a_named_account_with_an_unknown_list_is_left_to_agy(self) -> None:
        self.assertEqual(self.choose(C, "new-model", catalog_of(b="new-model")), C)
        self.assertEqual(self.choose(A, "", catalog_of(a="old-model")), A)


class WaitAuthenticatedTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "agy.log"
        self.anchor = Anchor(A, self.log)
        self.child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(self.child.wait)
        self.addCleanup(self.child.kill)

    def wait(self, timeout: float = 5.0, stop: bool = False) -> None:
        wait_authenticated(self.child, self.anchor, timeout=timeout, stop=lambda: stop)

    def sign_in(self, email: str, delay: float = 0.0) -> threading.Thread:
        def write() -> None:
            time.sleep(delay)
            self.log.write_text(
                f"I1 server.go] noise\nOAuth: authenticated successfully as {email}\n",
                encoding="utf-8",
            )

        thread = threading.Thread(target=write)
        thread.start()
        self.addCleanup(thread.join)
        return thread

    def test_returns_once_agy_reports_the_expected_account(self) -> None:
        self.sign_in(A, delay=0.3)
        self.wait()

    def test_the_comparison_ignores_letter_case(self) -> None:
        self.sign_in(A.upper())
        self.wait()

    def test_a_different_account_is_an_error(self) -> None:
        self.sign_in(B)
        with self.assertRaisesRegex(LaunchError, "不一致"):
            self.wait()

    def test_the_newest_login_line_counts(self) -> None:
        self.log.write_text(
            f"OAuth: authenticated successfully as {B}\nOAuth: authenticated successfully as {A}\n",
            encoding="utf-8",
        )
        self.wait()

    def test_times_out_without_a_login(self) -> None:
        with self.assertRaisesRegex(LaunchError, "超时"):
            self.wait(timeout=0.3)

    def test_agy_exiting_first_is_an_error(self) -> None:
        self.child.kill()
        self.child.wait()
        with self.assertRaisesRegex(LaunchError, "立即退出"):
            self.wait()

    def test_a_session_being_closed_ends_the_wait_quietly(self) -> None:
        self.wait(stop=True)


class PutBackTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.keychain = FakeKeychain()
        self.store = seed_store(
            AccountStore(self.keychain, Path(tmp.name) / "slot.lock"), ACCOUNTS, live=A
        )
        self.keychain.writes.clear()
        self.keychain.writes.clear()

    def test_restores_the_slot_when_something_else_replaced_it(self) -> None:
        original = self.store.slot_raw()
        assert original is not None
        with self.store.locked():
            self.store.write_slot(make_token(B, access="refreshed"))
            put_back(self.store, original, settle=0.0)
        self.assertEqual(self.store.slot_raw(), original)

    def test_harvests_refreshed_slot_token_before_putting_original_back(self) -> None:
        original = self.store.slot_raw()
        assert original is not None
        with self.store.locked():
            refreshed = make_token(B, access="fresh-from-agy", expiry="2026-11-26T00:00:00Z")
            self.store.write_slot(refreshed)
            put_back(self.store, original, settle=0.0)
        self.assertEqual(self.store.slot_raw(), original)
        backup = self.store.backup_raw(B)
        assert backup is not None
        self.assertIn("fresh-from-agy", format_file_slot(backup))

    def test_an_untouched_slot_is_not_rewritten(self) -> None:
        original = self.store.slot_raw()
        with self.store.locked():
            put_back(self.store, original, settle=0.0)
        self.assertEqual(self.keychain.writes, [])

    def test_an_originally_empty_slot_is_left_alone(self) -> None:
        with self.store.locked():
            put_back(self.store, None, settle=0.0)
        self.assertEqual(self.keychain.writes, [])


if __name__ == "__main__":
    unittest.main()
