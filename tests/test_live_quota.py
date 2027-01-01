"""LiveQuota: the status payloads of a session folded into the quota cache."""

from __future__ import annotations

import json
import os
import shlex
import stat
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from agylib import live_quota
from agylib.live_quota import (
    LiveQuota,
    for_session,
    model_label_from_status,
    quota_from_status,
)
from agylib.quota import AccountQuota, Bucket
from agylib.quota_observations import load as load_observations
from agylib.quota_observations import observations_path
from agylib.usage_cache import UsageCache, advance
from tests.support import FAKE_AGY
from tests.tmpdir import TempDirTestCase

PAYLOAD = (Path(__file__).parent / "fixtures" / "status_payload.json").read_text(encoding="utf-8")
EMAIL = "a@x.com"
EXPECTED = AccountQuota(
    "ok",
    {
        "gw": Bucket(80, "2026-12-09T11:25:35Z"),
        "g5": Bucket(38, "2026-12-04T07:34:04Z"),
        "cw": Bucket(100, ""),
        "c5": Bucket(100, ""),
    },
    tier_name="Google AI Pro",
)


def _payload(**changes: object) -> str:
    payload: dict[str, object] = {**json.loads(PAYLOAD), **changes}
    return json.dumps(payload)


class QuotaFromStatusTest(unittest.TestCase):
    def test_a_real_payload_gives_the_account_its_plan_and_four_limits(self) -> None:
        self.assertEqual(quota_from_status(PAYLOAD), (EMAIL, EXPECTED))

    def test_a_window_nobody_used_has_no_reset_to_count_down_to(self) -> None:
        reported = quota_from_status(PAYLOAD)
        assert reported is not None
        self.assertEqual(reported[1].buckets["c5"].reset, "")

    def test_a_limit_the_payload_does_not_list_is_unknown(self) -> None:
        limits: dict[str, object] = json.loads(PAYLOAD)["quota"]
        gemini_only = {name: v for name, v in limits.items() if name.startswith("gemini")}
        reported = quota_from_status(_payload(quota=gemini_only))
        assert reported is not None
        self.assertEqual(reported[1].buckets["gw"], EXPECTED.buckets["gw"])
        self.assertEqual((reported[1].buckets["cw"], reported[1].buckets["c5"]), (Bucket(),) * 2)

    def test_a_malformed_limit_is_unknown_but_the_others_are_kept(self) -> None:
        limits: dict[str, object] = json.loads(PAYLOAD)["quota"]
        for bad in ({"remaining_fraction": 1.5}, {"remaining_fraction": -0.1}, 1):
            for value in (bad, {"remaining_fraction": True}, {"remaining_fraction": "1"}):
                reported = quota_from_status(_payload(quota={**limits, "gemini-5h": value}))
                assert reported is not None
                self.assertEqual(reported[1].buckets["g5"], Bucket(), value)
                self.assertEqual(reported[1].buckets["gw"], EXPECTED.buckets["gw"])

    def test_a_payload_that_reports_no_limit_gives_nothing(self) -> None:
        none: list[object] = [{}, [], None, {"gemini-5h": {"remaining_fraction": 2}}]
        for quota in none:
            self.assertIsNone(quota_from_status(_payload(quota=quota)), quota)

    def test_a_payload_without_an_account_or_that_is_no_object_gives_nothing(self) -> None:
        for text in (_payload(email=""), _payload(email=None), "[]", "not json", ""):
            self.assertIsNone(quota_from_status(text), text)

    def test_a_missing_plan_leaves_the_tier_unknown(self) -> None:
        for plan in (None, 3, ""):
            reported = quota_from_status(_payload(plan_tier=plan))
            assert reported is not None
            self.assertEqual(reported[1].tier_name, "")

    def test_the_selected_model_label_is_read_from_the_payload(self) -> None:
        self.assertEqual(model_label_from_status(PAYLOAD), "Gemini 4 Neon (High)")
        self.assertEqual(model_label_from_status('{"model":{"id":"Only Id"}}'), "Only Id")
        for text in (
            "",
            "not json",
            "[]",
            "{}",
            '{"model":{}}',
            '{"model":{"display_name":"  ","id":3}}',
        ):
            self.assertEqual(model_label_from_status(text), "", text)


class LiveQuotaTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cache_path = self.tmp / "quota.json"
        self.live_file = self.tmp / "live" / "1.json"
        self.live = LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.live_file,
            user_settings=None,
            cache_path=self.cache_path,
            accounts=lambda: [EMAIL, "b@x.com"],
        )

    def _report(self, text: str = PAYLOAD, at: float | None = None) -> float:
        """What agy's status line leaves behind, as of `at`."""
        at = time.time() if at is None else at
        self.live_file.parent.mkdir(exist_ok=True)
        self.live_file.write_text(text, encoding="utf-8")
        os.utime(self.live_file, (at, at))
        return at

    def _entry(self, email: str = EMAIL) -> AccountQuota | None:
        entry = UsageCache.load(self.cache_path).get(email)
        return entry.latest.quota if entry else None

    def test_a_busy_cache_lock_leaves_the_payload_to_be_retried(self) -> None:
        self._report()
        with mock.patch("agylib.usage_cache.wait_exclusive") as lock:
            lock.return_value.__enter__.return_value = False
            self.live.sync()
        self.assertIsNone(self._entry())
        self.live.sync()
        self.assertIsNotNone(self._entry())

    def test_a_status_payload_records_its_exact_fractions_beside_the_cache(self) -> None:
        at = 1_000_000.25
        self._report(at=at)
        self.live.sync()
        observations = load_observations(observations_path(self.cache_path))
        by_bucket = {item.bucket: item for item in observations if item.account == EMAIL}
        self.assertEqual(set(by_bucket), {"gw", "g5", "cw", "c5"})
        self.assertTrue(all(item.exact for item in by_bucket.values()))
        self.assertAlmostEqual(by_bucket["g5"].remaining, 0.3848052)
        self.assertEqual(by_bucket["g5"].reset, "2026-12-04T07:34:04Z")
        self.assertEqual(by_bucket["c5"].reset, "")
        self.assertEqual(by_bucket["g5"].at_ms, round(at * 1000))

    def test_the_reported_quota_enters_the_cache_as_a_fresh_answer(self) -> None:
        at = self._report(at=1_000_000.0)
        self.live.sync()
        entry = UsageCache.load(self.cache_path).get(EMAIL)
        assert entry is not None
        self.assertEqual((entry.latest.quota, entry.good), (EXPECTED, entry.latest))
        self.assertEqual(entry.latest.at, at)

    def test_the_account_is_named_as_the_list_spells_it(self) -> None:
        self._report(_payload(email="A@X.com"))
        self.live.sync()
        self.assertEqual(self._entry(EMAIL), EXPECTED)
        self.assertIsNone(self._entry("A@X.com"))

    def test_an_account_that_is_not_listed_is_left_out(self) -> None:
        self._report(_payload(email="stranger@x.com"))
        self.live.sync()
        self.assertFalse(self.cache_path.exists())

    def test_an_answer_that_is_not_newer_than_the_cached_one_is_left_alone(self) -> None:
        older = AccountQuota("ok", {"gw": Bucket(7, "")})
        UsageCache({EMAIL: advance(None, older, 2_000_000.0)}, self.cache_path).save()
        self._report(at=1_000_000.0)
        self.live.sync()
        self.assertEqual(self._entry(), older)

    def test_models_and_plan_known_earlier_are_kept(self) -> None:
        known = AccountQuota(
            "ok",
            {"gw": Bucket(7, "")},
            members={"gemini": ("Gemini 3.8 Flash",)},
            tier_name="Google AI Ultra",
        )
        UsageCache({EMAIL: advance(None, known, 1.0)}, self.cache_path).save()
        self._report(_payload(plan_tier=None))
        self.live.sync()
        quota = self._entry()
        assert quota is not None
        self.assertEqual(quota.members, known.members)
        self.assertEqual(quota.tier_name, "Google AI Ultra")
        self.assertEqual(quota.buckets, EXPECTED.buckets)

    def test_a_good_answer_supersedes_a_refusal(self) -> None:
        refused = AccountQuota("ineligible", message="no")
        UsageCache({EMAIL: advance(None, refused, 1.0)}, self.cache_path).save()
        self._report()
        self.live.sync()
        self.assertEqual(self._entry(), EXPECTED)

    def test_an_unchanged_file_is_read_only_once(self) -> None:
        self._report()
        self.live.sync()
        self.cache_path.unlink()
        self.live.sync()
        self.assertFalse(self.cache_path.exists())
        self._report(at=time.time() + 5)
        self.live.sync()
        self.assertEqual(self._entry(), EXPECTED)

    def test_a_payload_without_quota_is_ignored_until_a_complete_one_comes(self) -> None:
        self._report(_payload(quota={}))
        self.live.sync()
        self.assertFalse(self.cache_path.exists())
        self._report(at=time.time() + 5)
        self.live.sync()
        self.assertEqual(self._entry(), EXPECTED)

    def test_what_the_previous_agy_reported_is_taken_before_the_next_one_starts(self) -> None:
        self._report()
        self.live.wrap(FAKE_AGY, [])
        self.assertEqual(self._entry(), EXPECTED)

    def test_no_report_changes_nothing(self) -> None:
        self.live.sync()
        self.assertFalse(self.cache_path.exists())

    def test_the_reported_model_label_follows_the_newest_payload(self) -> None:
        self.assertEqual(self.live.model_label(), "")
        self._report()
        self.live.sync()
        self.assertEqual(self.live.model_label(), "Gemini 4 Neon (High)")
        self._report(
            _payload(
                model={"id": "Claude Sonnet 5.5 (High)", "display_name": "Claude Sonnet 5.5 (High)"}
            ),
            at=time.time() + 5,
        )
        self.live.sync()
        self.assertEqual(self.live.model_label(), "Claude Sonnet 5.5 (High)")


class WrapTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.live = LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.tmp / "live" / "1.json",
            user_settings=None,
            cache_path=self.tmp / "quota.json",
            accounts=list,
        )

    def test_the_status_line_is_routed_through_the_helper_ahead_of_every_other_argument(
        self,
    ) -> None:
        args = ["--model", "m", "-i", "hi"]
        wrapped = self.live.wrap(FAKE_AGY, args)
        self.assertEqual(wrapped[0], "--settings")
        self.assertEqual(wrapped[2:], args)
        # Nothing but the status line: how agy renders is not this session's to change.
        self.assertEqual(list(json.loads(wrapped[1])), ["statusLine"])
        self.assertTrue((self.tmp / "bin" / "helper").is_file())
        self.assertTrue((self.tmp / "live").is_dir())

    @unittest.skipIf(sys.platform == "win32", "Windows has no file modes")
    def test_the_reports_directory_is_private(self) -> None:
        self.live.wrap(FAKE_AGY, [])
        self.assertEqual(stat.S_IMODE((self.tmp / "live").stat().st_mode), 0o700)

    def test_settings_chosen_by_the_caller_are_left_alone(self) -> None:
        for args in (["--settings", "{}"], ["--settings={}"], ["-c", "--settings", "x"]):
            self.assertEqual(self.live.wrap(FAKE_AGY, args), args)
        self.assertFalse((self.tmp / "bin").exists())

    def test_without_a_place_for_the_helper_the_arguments_stay_as_they_are(self) -> None:
        (self.tmp / "file").write_text("", encoding="utf-8")
        blocked = LiveQuota(
            helper=self.tmp / "file" / "helper",
            live_file=self.tmp / "live" / "1.json",
            user_settings=None,
            cache_path=self.tmp / "quota.json",
            accounts=list,
        )
        self.assertEqual(blocked.wrap(FAKE_AGY, ["-c"]), ["-c"])


class FullScreenWrapTest(TempDirTestCase):
    """A session that starts agy in full screen mode, where agy's own settings do not say."""

    def setUp(self) -> None:
        super().setUp()
        self.user = self.tmp / "settings.json"
        self.live = LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.tmp / "live" / "1.json",
            user_settings=self.user,
            cache_path=self.tmp / "quota.json",
            accounts=list,
            full_screen=True,
        )

    def _settings(self, args: list[str]) -> dict[str, object]:
        wrapped = self.live.wrap(FAKE_AGY, args)
        self.assertEqual((wrapped[0], wrapped[2:]), ("--settings", args))
        settings: dict[str, object] = json.loads(wrapped[1])
        return settings

    def test_agy_starts_in_full_screen_mode_beside_the_status_line(self) -> None:
        settings = self._settings(["-c"])
        self.assertEqual(sorted(settings), ["altScreenMode", "statusLine"])
        self.assertEqual(settings["altScreenMode"], "always")

    def test_a_mode_in_the_users_settings_is_left_to_the_user(self) -> None:
        self.user.write_text(json.dumps({"altScreenMode": "never"}), encoding="utf-8")
        self.assertEqual(list(self._settings([])), ["statusLine"])

    def test_settings_chosen_by_the_caller_are_left_alone(self) -> None:
        args = ["--settings", "{}"]
        self.assertEqual(self.live.wrap(FAKE_AGY, args), args)


@unittest.skipIf(sys.platform == "win32", "the stand-in agy is a shell script")
class SettingsFlagSupportTest(TempDirTestCase):
    """An agy that does not offer `--settings` would refuse to start with it."""

    def setUp(self) -> None:
        super().setUp()
        self.live = self._new_live()
        self.asked = self.tmp / "asked"

    def _new_live(self) -> LiveQuota:
        return LiveQuota(
            helper=self.tmp / "bin" / "helper",
            live_file=self.tmp / "live" / "1.json",
            user_settings=None,
            cache_path=self.tmp / "quota.json",
            accounts=list,
        )

    def _agy(self, help_text: str, code: int = 0) -> Path:
        """An agy that answers every run with `help_text` and notes that it was asked."""
        path = self.tmp / "agy"
        script = (
            f"#!/bin/sh\necho asked >> '{self.asked}'\ncat <<'EOF'\n{help_text}\nEOF\nexit {code}\n"
        )
        path.write_text(script, encoding="utf-8")
        path.chmod(0o755)
        return path

    def test_an_agy_that_lists_the_flag_gets_it(self) -> None:
        for listing in ("  --settings string  x", "  -s, --settings string  x"):
            wrapped = self._new_live().wrap(self._agy(listing), ["-c"])
            self.assertEqual(wrapped[0], "--settings", listing)

    def test_an_agy_that_does_not_list_the_flag_gets_the_arguments_unchanged(self) -> None:
        agy = self._agy("  --model string  x\n  --no-settings  x\nUse --settings to ...")
        self.assertEqual(self.live.wrap(agy, ["-c"]), ["-c"])
        self.assertFalse((self.tmp / "bin").exists())

    def test_an_agy_that_cannot_be_asked_gets_the_arguments_unchanged(self) -> None:
        self.assertEqual(self.live.wrap(self.tmp / "missing", ["-c"]), ["-c"])

    def test_an_agy_that_lists_nothing_gets_the_arguments_unchanged(self) -> None:
        self.assertEqual(self.live.wrap(self._agy("", code=1), ["-c"]), ["-c"])

    def test_the_answer_is_asked_for_only_once(self) -> None:
        agy = self._agy("  --settings string  x")
        for _ in range(3):
            self.live.wrap(agy, [])
        self.assertEqual(self.asked.read_text(encoding="utf-8").splitlines(), ["asked"])

    def test_a_caller_with_its_own_settings_does_not_ask(self) -> None:
        self.live.wrap(self._agy("  --settings string  x"), ["--settings", "{}"])
        self.assertFalse(self.asked.exists())


class SessionLifetimeTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cache_path = self.tmp / "quota.json"
        self.live_file = self.tmp / "live" / "1.json"
        self.live_file.parent.mkdir()
        self.live = LiveQuota(
            helper=self.tmp / "helper",
            live_file=self.live_file,
            user_settings=None,
            cache_path=self.cache_path,
            accounts=lambda: [EMAIL],
        )

    def _cached(self) -> bool:
        return UsageCache.load(self.cache_path).get(EMAIL) is not None

    def test_the_cache_follows_the_session_while_it_runs(self) -> None:
        with mock.patch.object(live_quota, "_SYNC_INTERVAL_SECONDS", 0.02):
            self.live.start()
            self.live_file.write_text(PAYLOAD, encoding="utf-8")
            deadline = time.monotonic() + 5
            while not self._cached() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.live.finish()
        self.assertTrue(self._cached())

    def test_what_the_session_reported_last_is_taken_when_it_ends(self) -> None:
        self.live.start()
        self.live_file.write_text(PAYLOAD, encoding="utf-8")
        self.live.finish()
        self.assertTrue(self._cached())
        self.assertFalse(self.live_file.exists())

    def test_a_report_left_by_an_earlier_process_with_the_same_pid_is_not_taken(self) -> None:
        self.live_file.write_text(PAYLOAD, encoding="utf-8")
        self.live.start()
        self.live.finish()
        self.assertFalse(self._cached())

    def test_reports_abandoned_by_killed_sessions_are_removed(self) -> None:
        old, recent = self.live_file.parent / "2.json.123", self.live_file.parent / "3.json"
        for report in (old, recent):
            report.write_text(PAYLOAD, encoding="utf-8")
        two_days_ago = time.time() - 2 * 24 * 3600
        os.utime(old, (two_days_ago, two_days_ago))
        self.live.start()
        self.live.finish()
        self.assertEqual((old.exists(), recent.exists()), (False, True))


class ForSessionTest(TempDirTestCase):
    def test_it_is_off_without_a_directory_for_the_reports(self) -> None:
        self.assertIsNone(for_session(None, list, self.tmp / "quota.json", live_dir=None))

    @unittest.skipIf(sys.platform == "win32", "Windows has no helper")
    def test_a_session_gets_a_report_file_named_after_its_process(self) -> None:
        live = for_session(
            None,
            list,
            self.tmp / "quota.json",
            live_dir=self.tmp / "live",
            helper=self.tmp / "helper",
        )
        assert live is not None
        report = shlex.split(json.loads(live.wrap(FAKE_AGY, [])[1])["statusLine"]["command"])[1]
        self.assertEqual(Path(report), self.tmp / "live" / f"{os.getpid()}.json")

    @unittest.skipIf(sys.platform == "win32", "Windows has no helper")
    def test_a_session_can_ask_for_full_screen_mode(self) -> None:
        live = for_session(
            None,
            list,
            self.tmp / "quota.json",
            live_dir=self.tmp / "live",
            helper=self.tmp / "helper",
            full_screen=True,
        )
        assert live is not None
        self.assertEqual(json.loads(live.wrap(FAKE_AGY, [])[1])["altScreenMode"], "always")

    def test_windows_has_none(self) -> None:
        with mock.patch.object(sys, "platform", "win32"):
            self.assertIsNone(for_session(None, list, live_dir=self.tmp / "live"))


if __name__ == "__main__":
    unittest.main()
