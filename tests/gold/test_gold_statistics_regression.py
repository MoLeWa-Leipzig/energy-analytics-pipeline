# Copyright 2026 Universität Leipzig
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Activity, coverage, utilisation and rolling energy statistics."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations.domain_tables.device_statistics.activity import (
    ActivityThresholdConfig,
    estimate_device_thresholds,
)
from src.gold_transformations.domain_tables.device_statistics.usage_patterns import (
    _build_gold_consumption_rolling_n_days,
    _build_gold_utilisation_daily,
    _build_gold_variability_daily,
)
from support import labels as display
from support.contract_manifest import GOLD_MANIFEST
from support.domain_fixtures import LABELS, domain_test_paths, rolling_rows
from support.gold_fixtures import gold_frame


class _StatisticsCase(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-statistics-'))).resolve()
        stack.enter_context(domain_test_paths(self.root))


class ActivityThresholdTests(_StatisticsCase):
    def test_positive_linear_p95_minimum_and_configuration_overrides(self) -> None:
        """Only positive readings contribute to the 95th percentile, which is 4.8 for values 1 through 5."""
        source = pd.DataFrame(
            {
                'device': ['A'] * 8 + ['B'] * 2 + ['C'] * 3,
                'power_kw': [1, 2, 3, 4, 5, 0, -99, np.nan, 0.1, 0.2, 0, -1, np.nan],
            }
        )
        before = source.copy(deep=True)
        expected = {'A': 0.72, 'B': 0.05, 'C': 0.05}
        actual = estimate_device_thresholds(source)
        self.assertEqual(set(actual), set(expected))
        assert_allclose([actual[k] for k in sorted(actual)], [0.72, 0.05, 0.05], rtol=1e-10, atol=1e-9)
        override = estimate_device_thresholds(source, min_kw=0.2, frac_of_p95=0.5)
        assert_allclose([override[k] for k in ['A', 'B', 'C']], [2.4, 0.2, 0.2], rtol=1e-10, atol=1e-9)
        config = ActivityThresholdConfig(min_kw=0.3, frac_of_p95=0.25)
        override = estimate_device_thresholds(source, config=config, min_kw=0.1)
        assert_allclose([override[k] for k in ['A', 'B', 'C']], [1.2, 0.1, 0.1], rtol=1e-10, atol=1e-9)
        override = estimate_device_thresholds(source, config=config, frac_of_p95=0.5)
        assert_allclose([override[k] for k in ['A', 'B', 'C']], [2.4, 0.3, 0.3], rtol=1e-10, atol=1e-9)
        self.assertEqual(estimate_device_thresholds(source.iloc[:0]), {})
        assert_frame_equal(source, before)


class DailyStatisticsTests(_StatisticsCase):
    def test_known_mean_sample_deviation_ramps_switches_and_no_group_leakage(self) -> None:
        """Alternating 0 and 1 kW gives a mean of 0.5 kW and two starts, independently of other days and devices."""
        frames = [
            gold_frame(pd.date_range('2025-02-03 23:40', periods=4, freq='5min'), power=[0, 1000, 0, 1000]),
            gold_frame(pd.date_range('2025-02-04 00:05', periods=2, freq='5min'), power=4000),
            gold_frame(pd.date_range('2025-02-03 23:40', periods=4, freq='5min'), device=display.HEAT_PUMP, power=2000),
        ]
        source = pd.concat(frames, ignore_index=True).iloc[::-1]
        before = source.copy(deep=True)
        thresholds = {display.EV_CHARGER: 0.5, display.HEAT_PUMP: 0.5}
        variability = _build_gold_variability_daily(source, thresholds).set_index(['device', 'date'])
        first = variability.loc[(display.EV_CHARGER, pd.Timestamp('2025-02-03'))]
        assert_allclose(
            first[['avg_power_kw', 'std_power_kw', 'cv_power', 'avg_ramp_rate_kw', 'max_ramp_rate_kw']].astype(float),
            [0.5, np.sqrt(1 / 3), np.sqrt(1 / 3) / 0.5, 1, 1],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertEqual(first['switch_count'], 2)
        self.assertEqual(first['utilisation_rate'], 0.5)
        for key in [(display.EV_CHARGER, pd.Timestamp('2025-02-04')), (display.HEAT_PUMP, pd.Timestamp('2025-02-03'))]:
            row = variability.loc[key]
            assert_allclose(
                row[['std_power_kw', 'avg_ramp_rate_kw', 'max_ramp_rate_kw']].astype(float),
                [0, 0, 0],
                rtol=1e-10,
                atol=1e-9,
            )
            self.assertEqual(row['switch_count'], 1)
        util = _build_gold_utilisation_daily(source, thresholds)
        row = util.loc[util['device'].eq(display.EV_CHARGER) & util['date'].eq(pd.Timestamp('2025-02-03'))].iloc[0]
        self.assertEqual(row['active_minutes'], 10)
        self.assertEqual(row['inactive_minutes'], 10)
        assert_allclose(row['utilisation_rate_full_day'], 2 / 288, rtol=0, atol=1e-12)
        assert_frame_equal(source, before)

    def test_missing_after_activity_counts_only_observations_in_both_tables_all_devices(self) -> None:
        """One active reading followed by two missing readings contributes five active minutes."""
        frames = [
            gold_frame(
                pd.date_range('2025-02-03 10:00', periods=3, freq='5min'),
                device=label,
                power=[1000, np.nan, np.nan],
                flags=[False, True, True],
            )
            for label in LABELS
        ]
        source = pd.concat(frames, ignore_index=True)
        thresholds = {label: 0.5 for label in LABELS}
        util = _build_gold_utilisation_daily(source, thresholds).set_index('device')
        var = _build_gold_variability_daily(source, thresholds).set_index('device')
        for label in LABELS:
            self.assertEqual(util.loc[label, 'active_minutes'], 5)
            self.assertEqual(util.loc[label, 'active_slots'], 1)
            self.assertEqual(util.loc[label, 'inactive_slots'], 0)
            self.assertEqual(var.loc[label, 'switch_count'], 1)
            for table in (util, var):
                self.assertEqual(table.loc[label, 'utilisation_rate'], 1)
                assert_allclose(table.loc[label, 'power_coverage_ratio'], 1 / 288, rtol=0, atol=1e-12)
                assert_allclose(table.loc[label, 'utilisation_rate_full_day'], 1 / 288, rtol=0, atol=1e-12)

    def test_missing_observations_do_not_create_ramps_or_new_switches(self) -> None:
        """Missing state is smoothed only for switches; observed counts and adjacent ramps remain separate."""
        source = gold_frame(
            pd.date_range('2025-02-03 00:05', periods=5, freq='5min'), power=[1000, np.nan, 1000, 0, 1000]
        )
        row = _build_gold_variability_daily(source, {display.EV_CHARGER: 0.5}).iloc[0]
        assert_allclose(
            row[['avg_power_kw', 'std_power_kw', 'avg_ramp_rate_kw', 'max_ramp_rate_kw']].astype(float),
            [0.75, 0.5, 1, 1],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertEqual(row['switch_count'], 2)
        self.assertEqual(row['utilisation_rate'], 0.75)
        leading = gold_frame(
            pd.date_range('2025-02-03 00:05', periods=4, freq='5min'), power=[np.nan, 1000, np.nan, 1000]
        )
        self.assertEqual(
            _build_gold_variability_daily(leading, {display.EV_CHARGER: 0.5})['switch_count'].tolist(), [1]
        )


class RollingStatisticsTests(_StatisticsCase):
    def test_first_thirtieth_thirty_first_records_and_sparse_dates_keep_observation_window(self) -> None:
        """The rolling sum uses up to 30 supplied records and retains the original dates."""
        for frequency in ('D', '2D'):
            with self.subTest(frequency=frequency):
                dates = pd.date_range('2025-01-01', periods=31, freq=frequency)
                seasons = [display.WINTER] * 31 if frequency == 'D' else [display.WINTER] * 30 + [display.SPRING]
                specs = [
                    (display.EV_CHARGER, 1),
                    (display.HEAT_PUMP, 2),
                    (display.COMPRESSOR, 3),
                    (display.SITE_TOTAL, 10),
                    (display.ALL_RESIDUE, 4),
                ]
                source = pd.concat(
                    [
                        rolling_rows(dates, label, [i * factor for i in range(1, 32)], seasons)
                        for label, factor in specs
                    ],
                    ignore_index=True,
                ).iloc[::-1]
                before = source.copy(deep=True)
                result = _build_gold_consumption_rolling_n_days(source)
                self.assertEqual(len(result), 155)
                self.assertEqual(set(result['date']), set(dates))
                for label, factor in specs:
                    rows = result.loc[result['device'].eq(label)].sort_values('date')
                    assert_allclose(
                        rows['rolling30_kwh'].iloc[[0, 29, 30]],
                        [factor, 465 * factor, 495 * factor],
                        rtol=1e-10,
                        atol=1e-9,
                    )
                    assert_allclose(rows['rolling30_share_of_total'], [factor / 10] * 31, rtol=1e-10, atol=1e-9)
                assert_frame_equal(source, before)


class MissingTotalRollingTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-no-total-')))
        stack.enter_context(domain_test_paths(self.root))
        self.dates = pd.to_datetime(['2025-01-01', '2025-02-15', '2025-03-01'])

    def test_missing_site_with_and_without_residues_keeps_energy_but_not_invented_shares(self) -> None:
        """Absent Gesamt gives NA shares, retaining sparse two-record rolling sums and rows."""
        devices = {display.EV_CHARGER: [2, 4, 6], display.HEAT_PUMP: [3, 6, 9], display.COMPRESSOR: [1, 2, 3]}
        residues = {
            display.EV_RESIDUE: [8, 16, 24],
            display.HEAT_PUMP_RESIDUE: [7, 14, 21],
            display.COMPRESSOR_RESIDUE: [9, 18, 27],
            display.ALL_RESIDUE: [4, 8, 12],
        }
        expected = {
            display.EV_CHARGER: [2, 6, 10],
            display.HEAT_PUMP: [3, 9, 15],
            display.COMPRESSOR: [1, 3, 5],
            display.EV_RESIDUE: [8, 24, 40],
            display.HEAT_PUMP_RESIDUE: [7, 21, 35],
            display.COMPRESSOR_RESIDUE: [9, 27, 45],
            display.ALL_RESIDUE: [4, 12, 20],
        }
        for include_residues in [False, True]:
            with self.subTest(include_residues=include_residues):
                rows = dict(devices)
                if include_residues:
                    rows.update(residues)
                source = pd.concat(
                    [rolling_rows(self.dates, label, values) for label, values in rows.items()], ignore_index=True
                ).iloc[::-1]
                before = source.copy(deep=True)
                result = _build_gold_consumption_rolling_n_days(source, n_days=2)
                self.assertEqual(
                    tuple(result),
                    GOLD_MANIFEST['domain_tables/device_statistics/gold_consumption_rolling_30_days.csv'][0],
                )
                self.assertEqual(len(result), len(source))
                self.assertEqual(set(result['device']), set(rows))
                self.assertTrue(result['rolling30_share_of_total'].isna().all())
                for label in rows:
                    group = result.loc[result['device'].eq(label)]
                    self.assertEqual(group['date'].tolist(), self.dates.tolist())
                    self.assertEqual(group['rolling30_kwh'].tolist(), expected[label])
                assert_frame_equal(source, before)


if __name__ == '__main__':
    unittest.main()
