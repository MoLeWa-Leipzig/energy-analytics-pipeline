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

"""UTC grids, bounded interpolation, outage recovery and interval arithmetic."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations.io import read_silver_single_devices
from src.silver_transformations.single_consumers.main import run_single_consumers_pipeline
from src.silver_transformations.single_consumers.resolution_outputs import (
    aggregate_to_5min,
    aggregate_to_15min,
    compute_outage_windows,
    compute_wh_per_step,
    interpolate_short_gaps,
    mask_outages,
    resample_to_30s,
)
from support.consumer_fixtures import DEVICES, FINAL_COLUMNS, utc_frame, write_ds
from support.isolation import tree_snapshot


class ConsumerGridTests(unittest.TestCase):
    def test_aligned_duplicate_readings_average_and_missing_grid_slots_stay_unknown(self) -> None:
        """Duplicate aligned readings average; the absent middle half-minute stays NaN."""
        frame = utc_frame(['2025-02-03T00:01:00Z', '2025-02-03T00:00:00Z', '2025-02-03T00:00:00Z'], [600, '100', '300'])
        before = frame.copy(deep=True)
        result = resample_to_30s(frame)
        self.assertEqual(
            result['time_utc'].tolist(), list(pd.date_range('2025-02-03', periods=3, freq='30s', tz='UTC'))
        )
        assert_allclose(result['power_w'], [200, np.nan, 600], rtol=1e-10, atol=1e-9, equal_nan=True)
        assert_frame_equal(frame, before)
        indexed = frame.drop(columns='time_utc').set_axis(pd.to_datetime(frame['time_utc']))
        assert_allclose(resample_to_30s(indexed)['power_w'], [200, np.nan, 600], equal_nan=True, rtol=1e-10, atol=1e-9)

    def test_readings_after_midnight_contribute_to_the_first_five_minutes(self) -> None:
        midnight = pd.Timestamp('2025-02-04 00:00', tz='Europe/Berlin')
        before = pd.date_range(end=midnight, periods=10, freq='30s')
        after = pd.date_range(midnight + pd.Timedelta(seconds=10), periods=10, freq='30s')
        grid = resample_to_30s(utc_frame(before.append(after), [0] * 10 + [1200] * 10))
        result = aggregate_to_5min(compute_wh_per_step(grid))
        self.assertEqual(result['time_local'].tolist(), [midnight, midnight + pd.Timedelta(minutes=5)])
        assert_allclose(result['energy_wh'], [0, 100])
        self.assertFalse(result['has_incomplete_input'].any())


class ConsumerInterpolationTests(unittest.TestCase):
    def test_whole_internal_gaps_at_each_device_limit_and_one_row_over(self) -> None:
        """Exactly 1/2/3 missing rows fill at 30/60/90 s; longer runs stay wholly missing."""
        for threshold in (30, 60, 90):
            for missing_count in (threshold // 30, threshold // 30 + 1):
                with self.subTest(threshold=threshold, missing=missing_count):
                    end = (missing_count + 1) * 30
                    frame = utc_frame(
                        pd.date_range('2025-02-03', periods=missing_count + 2, freq='30s', tz='UTC'),
                        [0] + [np.nan] * missing_count + [end],
                    ).set_index('time_utc', drop=False)
                    before = frame.copy(deep=True)
                    result = interpolate_short_gaps(frame, fill_threshold_s=threshold)
                    expected = (
                        list(range(0, end + 1, 30))
                        if missing_count * 30 <= threshold
                        else [0] + [np.nan] * missing_count + [end]
                    )
                    assert_allclose(result['power_w'], expected, rtol=1e-10, atol=1e-9, equal_nan=True)
                    assert_frame_equal(result.drop(columns='power_w'), frame.drop(columns='power_w'))
                    assert_frame_equal(frame, before)


class OutageRecoveryTests(unittest.TestCase):
    def test_real_boundary_chain_keeps_fractional_recovery_average_and_energy(
        self,
    ) -> None:
        """A gap of 600.05 seconds stays unknown and the first recovery bucket contributes 7.5 Wh at 900 W."""
        source = utc_frame(
            [
                '2025-02-03T00:00:15.100Z',
                '2025-02-03T00:10:15.150Z',
                '2025-02-03T00:10:25.900Z',
                '2025-02-03T00:10:45.000Z',
            ],
            [600, 600, 1200, 600],
        )
        before = source.copy(deep=True)
        windows = compute_outage_windows(source['time_utc'], fill_threshold_s=90)
        self.assertEqual(len(windows), 1)
        self.assertAlmostEqual(windows[0]['gap_s'], 600.05)
        grid = resample_to_30s(source)
        grid_before = grid.copy(deep=True)
        self.assertEqual(grid.index[0], pd.Timestamp('2025-02-03T00:00:30Z'))
        self.assertEqual(grid.loc[pd.Timestamp('2025-02-03T00:10:30Z'), 'power_w'], 900)
        masked = mask_outages(grid, windows)
        restored = interpolate_short_gaps(masked, fill_threshold_s=90)
        self.assertTrue(restored['power_w'].iloc[1:20].isna().all())
        assert_allclose(restored['power_w'].iloc[[0, 20, 21]], [600, 900, 600], rtol=1e-10, atol=1e-9)
        result = aggregate_to_5min(compute_wh_per_step(restored))
        assert_allclose(result['energy_wh'], [5, np.nan, 12.5], equal_nan=True, rtol=1e-10, atol=1e-9)
        self.assertTrue(result['has_incomplete_input'].all())
        assert_frame_equal(source, before)
        assert_frame_equal(grid, grid_before)


class PartialQuarterTests(unittest.TestCase):
    def test_complete_spring_and_repeated_autumn_quarters_keep_three_distinct_utc_slots(self) -> None:
        """Clock changes do not make fully supplied UTC quarters incomplete."""
        for date in ['2025-03-30T00:50Z', '2025-10-26T00:50Z']:
            with self.subTest(date=date):
                times = pd.date_range(date, periods=6, freq='5min')
                source = utc_frame(times, [120] * 6, energy=[10] * 6)
                before = source.copy(deep=True)
                result = aggregate_to_15min(source)
                self.assertEqual(result['time_utc'].tolist(), list(times[[2, 5]]))
                assert_allclose(result['energy_wh'], [30, 30], rtol=1e-10, atol=1e-9)
                self.assertFalse(result['has_incomplete_input'].any())
                assert_frame_equal(source, before)


class PartialQuarterPipelineTests(unittest.TestCase):
    def test_real_files_keep_partial_edge_flags_for_every_device_and_gold_reader(self) -> None:
        """All devices save 100 Wh for partial quarters and 150 Wh for the complete quarter, with matching flags."""
        with TemporaryDirectory(prefix='energy-pipeline-partial-quarter-') as directory:
            root = Path(directory)
            bronze, silver = root / 'bronze', root / 'silver'
            times = pd.date_range('2025-02-03T00:05:30Z', periods=70, freq='30s')
            for device in DEVICES:
                (bronze / device / 'emonio_data').mkdir(parents=True)
                write_ds(
                    bronze / device / 'platform_data' / 'invented.csv',
                    times,
                    **{'root.egy_watt': 600, 'root.egy_watt_a': 0, 'root.egy_watt_b': 0},
                )
            inputs = tree_snapshot(bronze)
            run_single_consumers_pipeline(str(bronze), str(silver))
            outputs = tree_snapshot(silver)
            run_single_consumers_pipeline(str(bronze), str(silver))
            self.assertEqual(tree_snapshot(silver), outputs)
            self.assertEqual(tree_snapshot(bronze), inputs)
            for device in DEVICES:
                with self.subTest(device=device):
                    five = pd.read_csv(silver / device / 'datasets' / f'{device}_consumption_5min.csv')
                    self.assertEqual(list(five), FINAL_COLUMNS)
                    self.assertEqual(len(five), 7)
                    self.assertFalse(five['has_incomplete_input'].any())
                    assert_allclose(five['energy_wh'], [50] * 7, rtol=1e-10, atol=1e-9)
                    for folder, prefix in [('datasets', 'consumption'), ('intermediate/before_gap_fill', 'prefill')]:
                        quarter = pd.read_csv(silver / device / folder / f'{device}_{prefix}_15min.csv')
                        self.assertEqual(list(quarter), FINAL_COLUMNS)
                        assert_allclose(quarter['power_w'], [600] * 3, rtol=1e-10, atol=1e-9)
                        assert_allclose(quarter['energy_wh'], [100, 150, 100], rtol=1e-10, atol=1e-9)
                        self.assertEqual(quarter['has_incomplete_input'].tolist(), [True, False, True])
                        self.assertFalse(quarter['is_low_coverage_day'].any())
            gold_input = read_silver_single_devices(path_base=silver, res_min='15min')
            for _, rows in gold_input.groupby('device'):
                self.assertEqual(rows['has_incomplete_input'].tolist(), [True, False, True])
                assert_allclose(rows['energy_wh'], [100, 150, 100], rtol=1e-10, atol=1e-9)


if __name__ == '__main__':
    unittest.main()
