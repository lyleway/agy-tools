"""The experimental quota estimate, its samples and its rolling calibration."""

from __future__ import annotations

import math
import unittest
from datetime import datetime

from agylib.quota_calibration import Sample, build_samples, calibrate, fit
from agylib.quota_estimate import default_calibration, estimate
from agylib.quota_observations import Observation
from agylib.stats_ledger import Entry, Ledger
from agylib.stats_records import ModelName
from agylib.stats_scan import BUCKET_MS, AccountRows
from tests.stats_report_fixture import TODAY, bucket_at, entry_of, row

NEON = ModelName("Gemini 4 Neon", "gemini-4-neon")
HELIUM = ModelName("Gemini Helium", "gemini-4-helium")
SONNET = ModelName("Claude Sonnet 5.5", "claude-sonnet-5-5")


class EstimateTest(unittest.TestCase):
    def test_the_default_estimate_gives_weights_ranges_and_raw_conversion_per_model(self) -> None:
        ledger = Ledger(
            {
                "/db/1.db": entry_of(
                    row(bucket_at(TODAY), model=1532, input=1_000, output=100, cache_read=9_000),
                    row(bucket_at(TODAY), model=1559, input=100, output=10, cache_read=0),
                    row(bucket_at(TODAY), model=1405, input=10, output=0, cache_read=0),
                    account="a@x.com",
                )
            },
            {1532: NEON, 1559: HELIUM, 1405: SONNET},
        )
        quota = estimate(ledger)
        self.assertTrue(quota.experimental)
        self.assertEqual(
            (quota.plan, quota.calibrated_at, quota.samples, quota.source),
            ("Google AI Pro", "2026-12-27", 8, "built-in"),
        )
        self.assertEqual((quota.beta, quota.gamma), (5.8, 0.0375))
        self.assertEqual(
            [model.model for model in quota.models], ["gemini-4-neon", "gemini-4-helium"]
        )
        self.assertEqual(quota.uncalibrated, ("Claude Sonnet 5.5",))

        neon, helium = quota.models
        self.assertEqual((neon.label, neon.weight), ("Gemini 4 Neon", 1.0))
        self.assertEqual(
            (neon.windows["5h"].units, neon.windows["5h"].low, neon.windows["5h"].high),
            (9_655_969, 9_000_909, 10_583_507),
        )
        self.assertAlmostEqual(neon.windows["month"].units, 37_571_765 * 30 / 7)
        neon_factor = 10_100 / (1_000 + 5.8 * 100 + 0.0375 * 9_000)
        self.assertAlmostEqual(neon.windows["5h"].raw or 0, 9_655_969 * neon_factor)
        self.assertAlmostEqual(neon.windows["week"].raw_low or 0, 34_651_885 * neon_factor)

        self.assertEqual((helium.label, helium.weight), ("Gemini Helium", 0.49))
        self.assertAlmostEqual(helium.windows["5h"].units, 9_655_969 / 0.49)
        helium_factor = 110 / (100 + 5.8 * 10)
        self.assertAlmostEqual(helium.windows["5h"].raw or 0, (9_655_969 / 0.49) * helium_factor)

    def test_a_model_with_no_rows_has_no_raw_conversion_and_an_empty_ledger_still_has_weights(
        self,
    ) -> None:
        quota = estimate(Ledger({}, {1532: NEON, 1559: HELIUM, 1405: SONNET}))
        self.assertEqual([model.raw_factor for model in quota.models], [None, None])
        self.assertIsNone(quota.models[0].windows["5h"].raw)
        self.assertEqual(quota.uncalibrated, ("Claude Sonnet 5.5",))
        empty = estimate(Ledger())
        self.assertEqual([model.label for model in empty.models], ["Gemini Neon", "Gemini Helium"])
        self.assertEqual(empty.uncalibrated, ())

    def test_a_report_carries_the_estimate_and_a_calibration_override(self) -> None:
        from agylib.stats_query import Query
        from agylib.stats_rates import Prices
        from tests.stats_report_fixture import report

        built = default_calibration()
        changed = type(built)(
            built.beta,
            built.gamma,
            built.weights,
            {"5h": 20_000_000.0, "week": 80_000_000.0},
            {"5h": (18_000_000.0, 22_000_000.0), "week": (72_000_000.0, 88_000_000.0)},
            9,
            "2026-12-28",
            "rolling",
        )
        from agylib.stats_totals import build_report

        ledger = Ledger({}, {1532: NEON})
        result = build_report(ledger, Query(), Prices({}), today=TODAY, calibration=changed)
        self.assertEqual(result.quota_estimates.samples, 9)
        self.assertEqual(result.quota_estimates.models[0].windows["5h"].units, 20_000_000.0)
        self.assertEqual(report(ledger).quota_estimates.samples, 8)


class SamplesTest(unittest.TestCase):
    def test_a_reading_pair_becomes_a_sample_with_usage_between_its_exact_times(self) -> None:
        start = bucket_at(TODAY, 12, 0)
        end = start + 2
        t0, t1 = start * BUCKET_MS, end * BUCKET_MS
        ledger = Ledger(
            {
                "/db/1.db": entry_of(
                    row(start, model=1532, input=100, output=10, cache_read=90),
                    row(start + 1, model=1559, input=50, output=5, cache_read=45),
                    account="a@x.com",
                )
            },
            {1532: NEON, 1559: HELIUM},
        )
        observations = (
            Observation(t0, "a@x.com", "g5", 0.90, "reset-1", True),
            Observation(t1, "a@x.com", "g5", 0.80, "reset-1", True),
            Observation(t1 + BUCKET_MS, "a@x.com", "g5", 0.79, "reset-1", True),
            Observation(t1 + 2 * BUCKET_MS, "a@x.com", "g5", 0.70, "reset-2", True),
        )
        samples = build_samples(observations, ledger, default_calibration().weights)
        self.assertEqual(len(samples), 1)
        sample = samples[0]
        self.assertEqual((sample.window, sample.at_ms), ("5h", t1))
        self.assertAlmostEqual(sample.used, 0.10)
        self.assertAlmostEqual(sample.error, math.hypot(0.002, 0.002))
        self.assertEqual(
            sample.by_model,
            {"gemini-4-neon": (100.0, 10.0, 90.0), "gemini-4-helium": (50.0, 5.0, 45.0)},
        )

    def test_a_sample_with_an_uncalibrated_model_or_too_small_a_drop_is_left_out(self) -> None:
        start = bucket_at(TODAY, 12, 0)
        t0, t1 = start * BUCKET_MS, (start + 1) * BUCKET_MS
        ledger = Ledger(
            {
                "/db/1.db": entry_of(
                    row(start, model=1405, input=100, output=10, cache_read=0),
                    account="a@x.com",
                )
            },
            {1405: SONNET},
        )
        observations = (
            Observation(t0, "a@x.com", "g5", 0.90, "r", True),
            Observation(t1, "a@x.com", "g5", 0.80, "r", True),
        )
        self.assertEqual(build_samples(observations, ledger, default_calibration().weights), ())

        ledger = Ledger(
            {"/db/1.db": entry_of(row(start, model=1532, input=100), account="a@x.com")},
            {1532: NEON},
        )
        observations = (
            Observation(t0, "a@x.com", "g5", 0.90, "r", True),
            Observation(t1, "a@x.com", "g5", 0.895, "r", True),
        )
        self.assertEqual(build_samples(observations, ledger, default_calibration().weights), ())

    def test_usage_at_a_partial_bucket_edge_is_prorated_by_time(self) -> None:
        start = bucket_at(TODAY, 12, 0)
        t0 = start * BUCKET_MS + BUCKET_MS // 2
        t1 = (start + 2) * BUCKET_MS
        ledger = Ledger(
            {
                "/db/1.db": entry_of(
                    row(start, model=1532, input=100, output=0, cache_read=0), account="a@x.com"
                )
            },
            {1532: NEON},
        )
        observations = (
            Observation(t0, "a@x.com", "g5", 0.90, "r", True),
            Observation(t1, "a@x.com", "g5", 0.80, "r", True),
        )
        sample = build_samples(observations, ledger, default_calibration().weights)[0]
        self.assertAlmostEqual(sample.by_model["gemini-4-neon"][0], 50.0)


def _samples(truth: dict[str, float]) -> list[Sample]:
    features = [
        ("5h", 0.002, (2_000_000, 150_000, 20_000_000), None),
        ("5h", 0.002, (1_000_000, 100_000, 10_000_000), (2_000_000, 150_000, 25_000_000)),
        ("5h", 0.003, None, (3_000_000, 200_000, 30_000_000)),
        ("week", 0.003, (3_000_000, 300_000, 60_000_000), None),
        ("week", 0.003, (2_000_000, 200_000, 40_000_000), (4_000_000, 300_000, 70_000_000)),
        ("week", 0.004, None, (5_000_000, 400_000, 80_000_000)),
    ]
    base = int(datetime(2026, 12, 27, 12, 0).timestamp() * 1000)
    result = []
    for index, (window, error, neon, helium) in enumerate(features):
        total = 0.0
        by_model = {}
        if neon is not None:
            total += neon[0] + truth["beta"] * neon[1] + truth["gamma"] * neon[2]
            by_model["gemini-4-neon"] = neon
        if helium is not None:
            total += truth["w9"] * (
                helium[0] + truth["beta"] * helium[1] + truth["gamma"] * helium[2]
            )
            by_model["gemini-4-helium"] = helium
        capacity = truth["C5"] if window == "5h" else truth["Cw"]
        result.append(Sample(window, total / capacity, error, by_model, base + index * 1000))
    return result


class CalibrationTest(unittest.TestCase):
    def test_too_few_samples_keep_the_built_in_calibration(self) -> None:
        samples = _samples(
            {"beta": 4.0, "gamma": 0.05, "w9": 0.4, "C5": 8_000_000.0, "Cw": 30_000_000.0}
        )
        fallback = default_calibration()
        self.assertIs(fit(samples[:5], fallback), fallback)
        self.assertEqual(calibrate(Ledger(), (), fallback), fallback)

    def test_fitting_recovers_the_parameters_from_clean_samples(self) -> None:
        truth = {"beta": 4.0, "gamma": 0.05, "w9": 0.4, "C5": 8_000_000.0, "Cw": 30_000_000.0}
        calibration = fit(_samples(truth), default_calibration())
        self.assertEqual(calibration.source, "rolling")
        self.assertEqual(calibration.samples, 6)
        self.assertEqual(calibration.calibrated_at, "2026-12-27")
        self.assertAlmostEqual(calibration.beta, truth["beta"], places=2)
        self.assertAlmostEqual(calibration.gamma, truth["gamma"], places=3)
        self.assertAlmostEqual(calibration.weights["gemini-4-helium"], truth["w9"], places=2)
        self.assertAlmostEqual(calibration.windows["5h"], truth["C5"], delta=100_000)
        self.assertAlmostEqual(calibration.windows["week"], truth["Cw"], delta=100_000)
        self.assertAlmostEqual(calibration.ranges["5h"][0], calibration.windows["5h"] * 0.85)
        self.assertAlmostEqual(calibration.ranges["5h"][1], calibration.windows["5h"] * 1.15)

    def test_noisy_or_impossible_samples_fall_back_rather_than_inventing_parameters(self) -> None:
        truth = {"beta": 4.0, "gamma": 0.05, "w9": 0.4, "C5": 8_000_000.0, "Cw": 30_000_000.0}
        samples = _samples(truth)
        noisy = [
            Sample(
                sample.window,
                sample.used * (1.0 + (5.0 if i % 2 else -5.0)),
                sample.error,
                sample.by_model,
                sample.at_ms,
            )
            for i, sample in enumerate(samples)
        ]
        fallback = default_calibration()
        self.assertIs(fit(noisy, fallback), fallback)

    def test_calibrate_builds_samples_from_observations_and_ledger(self) -> None:
        truth = {"beta": 4.0, "gamma": 0.05, "w9": 0.4, "C5": 8_000_000.0, "Cw": 30_000_000.0}
        base = bucket_at(TODAY, 9, 0)
        rows = []
        observations = []
        for index in range(6):
            bucket_key, capacity = ("g5", truth["C5"]) if index < 3 else ("gw", truth["Cw"])
            start = base + index * 4
            bucket = start
            neon = (1_000_000 + index * 100_000, 100_000, 10_000_000)
            helium = (500_000, 50_000, 5_000_000) if index % 2 else None
            rows.append(row(bucket, model=1532, input=neon[0], output=neon[1], cache_read=neon[2]))
            total = neon[0] + truth["beta"] * neon[1] + truth["gamma"] * neon[2]
            if helium is not None:
                rows.append(
                    row(bucket, model=1559, input=helium[0], output=helium[1], cache_read=helium[2])
                )
                total += truth["w9"] * (
                    helium[0] + truth["beta"] * helium[1] + truth["gamma"] * helium[2]
                )
            used = total / capacity
            reset = f"reset-{index}"
            t0 = bucket * BUCKET_MS
            t1 = (bucket + 1) * BUCKET_MS
            observations.append(Observation(t0, "a@x.com", bucket_key, 0.95, reset, True))
            observations.append(Observation(t1, "a@x.com", bucket_key, 0.95 - used, reset, True))
        ledger = Ledger(
            {
                "/db/1.db": Entry(
                    "cli", "stamp", "attr", (AccountRows("a@x.com", tuple(rows)),), 0, readable=True
                )
            },
            {1532: NEON, 1559: HELIUM},
        )
        calibration = calibrate(ledger, observations, default_calibration())
        self.assertEqual(calibration.source, "rolling")
        self.assertEqual(calibration.samples, 6)
        self.assertAlmostEqual(calibration.windows["5h"], truth["C5"], delta=200_000)
        self.assertAlmostEqual(calibration.windows["week"], truth["Cw"], delta=500_000)


if __name__ == "__main__":
    unittest.main()
