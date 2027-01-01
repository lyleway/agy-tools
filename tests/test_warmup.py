"""Starting unused weekly countdowns: pending families, requests, cooldown, state and forgetting."""

from __future__ import annotations

import collections.abc
import contextlib
import json
import threading
import unittest
from pathlib import Path
from unittest import mock

from agylib import probe, warmup
from agylib.agy_release import NO_AUTO_UPDATE_ENV
from agylib.catalog import Model
from agylib.errors import ProbeCancelledError
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota, Usage, parse_usage, reset_epoch
from agylib.state_file import read_object
from agylib.warmup import (
    COOLDOWN_SECONDS,
    REQUEST_TIMEOUT_SECONDS,
    WARMUP_PROMPT,
    pending_families,
    statuses,
    warm_unused_weekly,
)
from tests.probe_results import REAL_USAGE
from tests.quota_figures import ok, with_resets
from tests.tmpdir import TempDirTestCase

NOW = 50_000.0
EMAIL = "a@x.com"
GEMINI = Model("gemini-4-neon-xhigh", "Gemini 4 Neon (XHigh)")
CLAUDE = Model("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)")
MODELS: tuple[Model, ...] = (GEMINI, CLAUDE)
FALLBACK_MODELS: tuple[Model, ...] = (
    Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)"),
    Model("claude-opus-4-6-thinking", "Claude Opus 4.6 (Thinking)"),
)
SUCCESS = AgyResult(0, "ok", "")
TIMEOUT = AgyResult(-1, "", "查询超时", "timeout")


def _usage() -> tuple[AccountQuota, Usage]:
    usage = parse_usage(REAL_USAGE)
    assert usage is not None
    return AccountQuota("ok", usage.buckets(), usage.members), usage


def _args(model: Model) -> list[str]:
    return [
        "--model",
        model.id,
        "--disable-slash-commands",
        "--print-timeout",
        "30s",
        "-p",
        WARMUP_PROMPT,
    ]


def _write_state(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _warmed(usage: Usage, family: str, at: float) -> dict[str, object]:
    key = "gw" if family == "gemini" else "cw"
    reset_at = reset_epoch(usage.buckets()[key].reset)
    assert reset_at is not None
    return {"attempt_at": at, "phase": "warmed", "reset_at": reset_at}


class PendingFamiliesTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "warmup.json"

    def _pending(
        self, quota: AccountQuota, models: tuple[Model, ...] | None = MODELS, now: float = NOW
    ) -> tuple[str, ...]:
        return pending_families(EMAIL, quota, models, now, state_path=self.path)

    def test_both_unused_families_are_pending_in_order_without_touching_the_state(self) -> None:
        self.assertEqual(self._pending(ok()), ("gemini", "claude"))
        self.assertFalse(self.path.exists())

    def test_each_family_is_judged_on_its_own_weekly_window(self) -> None:
        claude_unused = with_resets(NOW, gw=(80, 4.0), cw=(100, None))
        gemini_unused = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        no_unused = with_resets(NOW, gw=(80, 4.0), cw=(80, 4.0))
        self.assertEqual(self._pending(claude_unused), ("claude",))
        self.assertEqual(self._pending(gemini_unused), ("gemini",))
        self.assertEqual(self._pending(no_unused), ())

    def test_an_expired_weekly_reset_is_an_unused_cycle(self) -> None:
        expired = with_resets(NOW, gw=(60, -1.0), cw=(80, 4.0))
        self.assertEqual(self._pending(expired), ("gemini",))

    def test_a_family_without_a_listed_model_is_skipped(self) -> None:
        self.assertEqual(self._pending(ok(), (GEMINI,)), ("gemini",))
        self.assertEqual(self._pending(ok(), (CLAUDE,)), ("claude",))
        self.assertEqual(self._pending(ok(), None), ())
        self.assertEqual(self._pending(ok(), ()), ())

    def test_a_non_ok_report_is_never_judged(self) -> None:
        for status in ("timeout", "error", "ineligible", "auth_failed", "parse_err"):
            with self.subTest(status=status):
                quota = AccountQuota(status, ok().buckets)
                self.assertEqual(self._pending(quota), ())

    def test_an_attempt_inside_the_cooldown_waits_for_it_to_expire(self) -> None:
        _write_state(
            self.path,
            {
                "accounts": {
                    EMAIL: {
                        "gemini": {"attempt_at": NOW - COOLDOWN_SECONDS + 1},
                        "claude": {"attempt_at": NOW - 10},
                    }
                }
            },
        )
        self.assertEqual(self._pending(ok()), ())
        _write_state(
            self.path,
            {
                "accounts": {
                    EMAIL: {
                        "gemini": {"attempt_at": NOW - COOLDOWN_SECONDS},
                        "claude": {"attempt_at": NOW - 10},
                    }
                }
            },
        )
        self.assertEqual(self._pending(ok()), ("gemini",))
        _write_state(self.path, {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW + 10}}}})
        self.assertEqual(self._pending(ok()), ("gemini", "claude"))

    def test_forget_drops_only_that_accounts_attempts(self) -> None:
        _write_state(
            self.path,
            {
                "accounts": {
                    EMAIL: {"gemini": {"attempt_at": NOW}},
                    "b@x.com": {"claude": {"attempt_at": NOW}},
                },
                "version": 1,
            },
        )
        warmup.forget(EMAIL, self.path)
        self.assertEqual(
            read_object(self.path),
            {"accounts": {"b@x.com": {"claude": {"attempt_at": NOW}}}, "version": 1},
        )
        missing = self.tmp / "missing.json"
        warmup.forget(EMAIL, missing)
        self.assertFalse(missing.exists())

    def test_forget_tolerates_a_busy_or_unwritable_state(self) -> None:
        _write_state(self.path, {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW}}}})
        with mock.patch.object(warmup, "update_object", return_value=False):
            warmup.forget(EMAIL, self.path)
        with mock.patch.object(warmup, "update_object", side_effect=OSError("read-only")):
            warmup.forget(EMAIL, self.path)
        self.assertEqual(
            read_object(self.path), {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW}}}}
        )

    def test_a_bare_timestamp_counts_as_a_cooldown_attempt(self) -> None:
        _write_state(self.path, {"accounts": {EMAIL: {"gemini": NOW - 10, "claude": NOW - 10}}})
        self.assertEqual(self._pending(ok()), ())
        self.assertEqual(
            statuses(ok(), MODELS, warmup.load_attempts(self.path).get(EMAIL, {}), NOW),
            {
                "gemini": warmup.WarmupState("pending", NOW - 10 + COOLDOWN_SECONDS),
                "claude": warmup.WarmupState("pending", NOW - 10 + COOLDOWN_SECONDS),
            },
        )

    def test_damaged_state_counts_as_no_previous_attempt(self) -> None:
        cases: tuple[object, ...] = (
            "not json",
            {"accounts": []},
            {"accounts": {EMAIL: "bad"}},
            {"accounts": {EMAIL: {"gemini": "soon", "claude": True}}},
            {"accounts": {EMAIL: {"gemini": {"attempt_at": "soon"}}}},
        )
        for index, payload in enumerate(cases):
            with self.subTest(payload=payload):
                path = self.tmp / f"damaged-{index}.json"
                if isinstance(payload, str):
                    path.write_text(payload, encoding="utf-8")
                else:
                    _write_state(path, payload)
                self.assertEqual(
                    pending_families(EMAIL, ok(), MODELS, NOW, state_path=path),
                    ("gemini", "claude"),
                )

    def test_statuses_report_pending_warming_and_auto_warmed(self) -> None:
        unused = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        self.assertEqual(
            statuses(unused, MODELS, {}, NOW),
            {"gemini": warmup.WarmupState("pending")},
        )
        self.assertEqual(
            statuses(
                unused,
                MODELS,
                {"gemini": warmup.Attempt(NOW - 5, "warming")},
                NOW,
            ),
            {"gemini": warmup.WarmupState("warming")},
        )
        expected_usage, _ = _usage()
        reset = reset_epoch(expected_usage.buckets["gw"].reset or "")
        self.assertIsNotNone(reset)
        assert reset is not None
        record = warmup.Attempt(NOW, "warmed", reset)
        self.assertEqual(
            statuses(expected_usage, MODELS, {"gemini": record}, NOW),
            {"gemini": warmup.WarmupState("warmed")},
        )
        self.assertEqual(
            statuses(expected_usage, MODELS, {"gemini": record}, reset + 1),
            {"gemini": warmup.WarmupState("pending")},
        )

    def test_a_failed_attempt_shows_pending_with_its_retry_time_during_cooldown(self) -> None:
        unused = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        attempt = warmup.Attempt(NOW - 10)
        self.assertEqual(
            statuses(unused, MODELS, {"gemini": attempt}, NOW),
            {"gemini": warmup.WarmupState("pending", NOW - 10 + COOLDOWN_SECONDS)},
        )
        self.assertEqual(
            statuses(unused, MODELS, {"gemini": attempt}, NOW + COOLDOWN_SECONDS),
            {"gemini": warmup.WarmupState("pending")},
        )

    def test_stale_warming_and_mismatched_reset_do_not_stick(self) -> None:
        unused = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        self.assertEqual(
            statuses(
                unused,
                MODELS,
                {"gemini": warmup.Attempt(NOW - warmup.WARMING_TTL_SECONDS)},
                NOW,
            ),
            {
                "gemini": warmup.WarmupState(
                    "pending", NOW - warmup.WARMING_TTL_SECONDS + COOLDOWN_SECONDS
                )
            },
        )
        expected_usage, _ = _usage()
        self.assertEqual(
            statuses(
                expected_usage,
                MODELS,
                {"gemini": warmup.Attempt(NOW, "warmed", 1.0)},
                NOW,
            ),
            {},
        )

    def test_a_user_used_window_has_no_warmup_status(self) -> None:
        active = with_resets(NOW, gw=(80, 4.0), cw=(80, 4.0))
        self.assertEqual(statuses(active, MODELS, {}, NOW), {})
        self.assertEqual(statuses(with_resets(NOW, gw=(100, None)), None, {}, NOW), {})
        self.assertEqual(statuses(AccountQuota("timeout"), MODELS, {}, NOW), {})


class WarmUnusedWeeklyTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.home = ProbeHome(EMAIL, self.tmp / "homes")
        self.path = self.tmp / "warmup.json"
        self.run_agy = mock.Mock(return_value=SUCCESS)
        self.query_usage = mock.Mock(return_value=AgyResult(0, REAL_USAGE, ""))
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(probe, "run_agy", self.run_agy))
        stack.enter_context(mock.patch.object(probe, "query_usage", self.query_usage))

    def _warm(
        self,
        quota: AccountQuota,
        models: tuple[Model, ...] | None = MODELS,
        *,
        now: float = NOW,
        cancel: threading.Event | None = None,
        state_path: Path | None = None,
        on_warming: collections.abc.Callable[[str], None] | None = None,
    ) -> AccountQuota:
        return warm_unused_weekly(
            EMAIL,
            self.home,
            quota,
            models,
            now=now,
            cancel=cancel,
            state_path=state_path or self.path,
            on_warming=on_warming,
        )

    def test_both_unused_families_get_one_request_each_with_the_default_model(self) -> None:
        quota = ok()
        expected_usage, usage = _usage()
        warmed = self._warm(quota)
        self.assertEqual(warmed.buckets, expected_usage.buckets)
        self.assertEqual(warmed.members, expected_usage.members)
        self.assertEqual(
            self.run_agy.call_args_list,
            [
                mock.call(
                    self.home.path,
                    _args(GEMINI),
                    REQUEST_TIMEOUT_SECONDS,
                    cancel=None,
                    extra_env={NO_AUTO_UPDATE_ENV: "true"},
                    cwd=self.home.path,
                ),
                mock.call(
                    self.home.path,
                    _args(CLAUDE),
                    REQUEST_TIMEOUT_SECONDS,
                    cancel=None,
                    extra_env={NO_AUTO_UPDATE_ENV: "true"},
                    cwd=self.home.path,
                ),
            ],
        )
        for call in self.run_agy.call_args_list:
            self.assertNotIn("--effort", call.args[1])
        self.query_usage.assert_called_once_with(self.home.path, None)
        self.assertEqual(
            read_object(self.path),
            {
                "accounts": {
                    EMAIL: {
                        "gemini": _warmed(usage, "gemini", NOW),
                        "claude": _warmed(usage, "claude", NOW),
                    }
                }
            },
        )
        self.assertEqual(usage.buckets(), expected_usage.buckets)

    def test_only_the_unused_family_is_warmed(self) -> None:
        claude_unused = with_resets(NOW, gw=(80, 4.0), cw=(100, None))
        warmed = self._warm(claude_unused)
        self.run_agy.assert_called_once()
        self.assertEqual(self.run_agy.call_args.args[1], _args(CLAUDE))
        self.query_usage.assert_called_once()
        expected_usage, usage = _usage()
        self.assertEqual(
            read_object(self.path),
            {"accounts": {EMAIL: {"claude": _warmed(usage, "claude", NOW)}}},
        )
        self.assertEqual(warmed.buckets, expected_usage.buckets)

    def test_no_unused_family_sends_and_writes_nothing(self) -> None:
        quota = with_resets(NOW, gw=(80, 4.0), cw=(80, 4.0))
        self.assertEqual(self._warm(quota), quota)
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_unknown_models_or_a_missing_family_send_no_request(self) -> None:
        self.assertEqual(self._warm(ok(), None), ok())
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()
        self.assertFalse(self.path.exists())

        self._warm(ok(), (GEMINI,))
        self.run_agy.assert_called_once()
        self.assertEqual(self.run_agy.call_args.args[1], _args(GEMINI))

    def test_a_listed_family_model_is_the_fallback_for_the_default(self) -> None:
        self._warm(ok(), FALLBACK_MODELS)
        models = [call.args[1][1] for call in self.run_agy.call_args_list]
        self.assertEqual(models, ["gemini-3.8-flash-high", "claude-opus-4-6-thinking"])

    def test_a_timeout_counts_as_sent_and_the_quota_is_read_again(self) -> None:
        self.run_agy.return_value = TIMEOUT
        quota = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        warmed = self._warm(quota)
        self.query_usage.assert_called_once_with(self.home.path, None)
        expected_usage, _ = _usage()
        self.assertEqual(warmed.buckets, expected_usage.buckets)

    def test_a_failed_request_leaves_the_quota_untouched_and_is_not_rechecked(self) -> None:
        self.run_agy.return_value = AgyResult(1, "", "error")
        quota = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        self.assertEqual(self._warm(quota), quota)
        self.query_usage.assert_not_called()
        self.assertEqual(
            read_object(self.path), {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW}}}}
        )

    def test_one_sent_family_checks_the_quota_even_when_the_other_failed(self) -> None:
        self.run_agy.side_effect = [AgyResult(1, "", "error"), SUCCESS]
        warmed = self._warm(ok())
        self.query_usage.assert_called_once()
        expected_usage, _ = _usage()
        self.assertEqual(warmed.buckets, expected_usage.buckets)

    def test_a_failed_follow_up_usage_leaves_the_original_quota(self) -> None:
        quota = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        answers = {
            "timeout": TIMEOUT,
            "exit": AgyResult(1, "", "boom"),
            "parse": AgyResult(0, "not json", ""),
        }
        for name, answer in answers.items():
            with self.subTest(name=name):
                self.query_usage.return_value = answer
                state_path = self.tmp / f"warmup-{name}.json"
                self.assertEqual(self._warm(quota, state_path=state_path), quota)

    def test_the_cooldown_blocks_retries_until_it_expires(self) -> None:
        self.query_usage.return_value = TIMEOUT
        quota = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        self._warm(quota)
        self.run_agy.reset_mock()
        self.query_usage.reset_mock()

        self.query_usage.return_value = AgyResult(0, REAL_USAGE, "")
        self.assertEqual(self._warm(quota, now=NOW + COOLDOWN_SECONDS - 1), quota)
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()

        warmed = self._warm(quota, now=NOW + COOLDOWN_SECONDS)
        self.run_agy.assert_called_once()
        self.query_usage.assert_called_once()
        expected_usage, usage = _usage()
        self.assertEqual(warmed.buckets, expected_usage.buckets)
        self.assertEqual(
            read_object(self.path),
            {"accounts": {EMAIL: {"gemini": _warmed(usage, "gemini", NOW + COOLDOWN_SECONDS)}}},
        )

    def test_a_quota_with_future_resets_needs_no_cooldown_to_stop(self) -> None:
        expected_usage, usage = _usage()
        state_path = self.tmp / "other-warmup.json"
        self.assertEqual(self._warm(expected_usage, state_path=state_path), expected_usage)
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()
        self.assertEqual(expected_usage.buckets, usage.buckets())

    def test_a_state_file_that_cannot_be_written_skips_without_raising(self) -> None:
        blocker = self.tmp / "blocked"
        blocker.mkdir()
        quota = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        self.assertEqual(self._warm(quota, state_path=blocker), quota)
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()

    def test_a_lock_that_stays_busy_skips_the_attempt(self) -> None:
        with mock.patch.object(warmup, "update_object", return_value=False):
            quota = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
            self.assertEqual(self._warm(quota), quota)
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()

    def test_cancel_before_start_raises_and_records_nothing(self) -> None:
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(ProbeCancelledError):
            self._warm(ok(), cancel=cancel)
        self.run_agy.assert_not_called()
        self.query_usage.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_cancel_between_families_stops_before_the_second_request(self) -> None:
        cancel = threading.Event()

        def first_request(*_args: object, **_kwargs: object) -> AgyResult:
            cancel.set()
            return SUCCESS

        self.run_agy.side_effect = first_request
        with self.assertRaises(ProbeCancelledError):
            self._warm(ok(), cancel=cancel)
        self.run_agy.assert_called_once()
        self.assertEqual(self.run_agy.call_args.args[1], _args(GEMINI))
        self.query_usage.assert_not_called()
        self.assertEqual(
            read_object(self.path), {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW}}}}
        )

    def test_the_cancel_flag_reaches_every_request(self) -> None:
        cancel = threading.Event()
        self._warm(ok(), cancel=cancel)
        for call in self.run_agy.call_args_list:
            self.assertIs(call.kwargs["cancel"], cancel)
        self.query_usage.assert_called_once_with(self.home.path, cancel)

    def test_concurrent_warmups_send_once_per_family(self) -> None:
        barrier = threading.Barrier(2)
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                barrier.wait(2.0)
                self._warm(ok())
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5.0)
        self.assertEqual(errors, [])
        models = sorted(call.args[1][1] for call in self.run_agy.call_args_list)
        self.assertEqual(models, ["claude-sonnet-5-5-high", "gemini-4-neon-xhigh"])
        _, usage = _usage()
        self.assertEqual(
            read_object(self.path),
            {
                "accounts": {
                    EMAIL: {
                        "gemini": _warmed(usage, "gemini", NOW),
                        "claude": _warmed(usage, "claude", NOW),
                    }
                }
            },
        )

    def test_warming_state_is_recorded_and_announced_before_each_request(self) -> None:
        observed: list[tuple[str, object]] = []

        def on_warming(family: str) -> None:
            observed.append((family, read_object(self.path)))

        self._warm(ok(), on_warming=on_warming)
        self.assertEqual(
            observed,
            [
                (
                    "gemini",
                    {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW, "phase": "warming"}}}},
                ),
                (
                    "claude",
                    {
                        "accounts": {
                            EMAIL: {
                                "gemini": {"attempt_at": NOW, "phase": "warming"},
                                "claude": {"attempt_at": NOW, "phase": "warming"},
                            }
                        }
                    },
                ),
            ],
        )

    def test_a_failed_follow_up_query_clears_the_warming_state_but_keeps_the_cooldown(self) -> None:
        self.query_usage.return_value = TIMEOUT
        quota = with_resets(NOW, gw=(100, None), cw=(80, 4.0))
        self.assertEqual(self._warm(quota), quota)
        self.assertEqual(
            read_object(self.path), {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW}}}}
        )
        self.assertEqual(
            statuses(quota, MODELS, warmup.load_attempts(self.path).get(EMAIL, {}), NOW),
            {"gemini": warmup.WarmupState("pending", NOW + COOLDOWN_SECONDS)},
        )

    def test_cancellation_during_a_request_clears_its_warming_state(self) -> None:
        cancel = threading.Event()

        def request_cancelled(*_args: object, **_kwargs: object) -> AgyResult:
            cancel.set()
            raise ProbeCancelledError

        self.run_agy.side_effect = request_cancelled
        with self.assertRaises(ProbeCancelledError):
            self._warm(ok(), cancel=cancel)
        self.assertEqual(
            read_object(self.path), {"accounts": {EMAIL: {"gemini": {"attempt_at": NOW}}}}
        )


if __name__ == "__main__":
    unittest.main()
