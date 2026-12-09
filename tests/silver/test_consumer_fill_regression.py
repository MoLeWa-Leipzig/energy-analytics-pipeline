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

"""Exact logger matching, phase support, quarter reconciliation and device runners."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.silver_transformations.single_consumers.main import run_single_consumers_pipeline
from src.silver_transformations.single_consumers.resolution_outputs import (
    backfill_15min_with_emonio,
    propagate_15min_fill_to_5min,
)
from support.consumer_fixtures import DEVICES, FINAL_COLUMNS, utc_frame, write_device_smoke, write_ds, write_emonio
from support.isolation import tree_snapshot


class _ConsumerFillCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-consumer-fill-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.helper = self.root / 'helper'
        self.helper.mkdir()


class EmonioBackfillTests(_ConsumerFillCase):
    def test_exact_matches_replace_missing_or_flagged_rows_for_all_devices(self) -> None:
        """Each device uses exact UTC matches and preserves healthy measurements."""
        times = pd.date_range('2025-02-03T00:15:00Z', periods=4, freq='15min')
        for device in DEVICES:
            with self.subTest(device=device):
                directory = self.helper / device
                path = write_emonio(directory / 'synthetic.csv', times[:3], [(0, 20, 100)] * 3)
                before_bytes = path.read_bytes()
                frame = utc_frame(
                    times,
                    [np.nan, 999, 240, np.nan],
                    energy=[np.nan, 249.75, 60, np.nan],
                    flags=[True, True, False, True],
                )
                frame['is_low_coverage_day'] = True
                before = frame.copy(deep=True)
                result = backfill_15min_with_emonio(frame, str(directory))
                assert_allclose(result['power_w'], [120, 120, 240, np.nan], equal_nan=True, rtol=1e-10, atol=1e-9)
                assert_allclose(result['energy_wh'], [30, 30, 60, np.nan], equal_nan=True, rtol=1e-10, atol=1e-9)
                self.assertEqual(result['has_incomplete_input'].tolist(), [False, False, False, True])
                self.assertEqual(result['is_low_coverage_day'].tolist(), [True] * 4)
                self.assertEqual(result['time_utc'].tolist(), list(times))
                assert_frame_equal(frame, before)
                self.assertEqual(path.read_bytes(), before_bytes)

    def test_no_nearest_time_match_and_out_of_range_helper_cannot_change_rows(self) -> None:
        """Aligned target+1 second and out-of-range logger readings do not match."""
        target = pd.Timestamp('2025-02-03T00:15:00Z')
        write_emonio(self.helper / 'synthetic.csv', [target, target + pd.Timedelta(hours=2)], [(0, 20, 100)] * 2)
        frame = utc_frame(
            [target + pd.Timedelta(seconds=1), target + pd.Timedelta(minutes=15)],
            [np.nan, 240],
            energy=[np.nan, 60],
            flags=[True, False],
        )
        result = backfill_15min_with_emonio(frame, str(self.helper))
        assert_frame_equal(result, frame)


class ConsumerPipelineTests(_ConsumerFillCase):
    def test_device_folder_controls_output_and_fill_limit_under_custom_roots(self) -> None:
        parent = self.root / 'main_compressor'
        bronze, silver = parent / 'bronze', parent / 'silver'
        for device in DEVICES:
            source = write_device_smoke(bronze, device)
            pd.read_csv(source).drop(index=[2, 3]).to_csv(source, index=False)
        before = {p.relative_to(bronze): p.read_bytes() for p in bronze.rglob('*.csv')}

        run_single_consumers_pipeline(str(bronze), str(silver))

        self.assertEqual(sorted(p.name for p in silver.iterdir()), sorted(DEVICES))
        for device, expected_wh in [('ev_charger', 40), ('heatpump_compressor', 50), ('main_compressor', 50)]:
            with self.subTest(device=device):
                path = silver / device / 'datasets' / f'{device}_consumption_5min.csv'
                first_interval = pd.read_csv(path).iloc[0]
                # The two missing half-minute readings exceed only the EV's 30-second limit.
                self.assertAlmostEqual(first_interval['energy_wh'], expected_wh)
                self.assertEqual(bool(first_interval['has_incomplete_input']), device == 'ev_charger')
        self.assertEqual({p.relative_to(bronze): p.read_bytes() for p in bronze.rglob('*.csv')}, before)


class LoggerPhaseSupportTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-logger-phases-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_real_all_device_pipelines_keep_outage_unknown_with_incomplete_logger_triplets(self) -> None:
        """An incomplete logger quarter leaves the outage unknown in each device output."""
        bronze, silver = self.root / 'bronze', self.root / 'silver'
        bad = {
            'ev_charger': (None, None, None),
            'heatpump_compressor': (100, None, 300),
            'main_compressor': ('bad', 200, 300),
        }
        for device in DEVICES:
            path = write_device_smoke(bronze, device)
            frame = pd.read_csv(path)
            tail = frame.iloc[:30].copy()
            tail['time'] = pd.to_datetime(tail['time'], utc=True) + pd.Timedelta(minutes=30)
            pd.concat([frame.iloc[:30], tail], ignore_index=True).to_csv(path, index=False)
            write_emonio(bronze / device / 'emonio_data/helper.csv', ['2025-02-03T00:30:00Z'], [bad[device]])
        sources = tree_snapshot(bronze)
        run_single_consumers_pipeline(str(bronze), str(silver))
        for device in DEVICES:
            with self.subTest(device=device):
                folder = silver / device
                for resolution, times in [
                    ('5min', ['2025-02-03 00:20:00', '2025-02-03 00:25:00', '2025-02-03 00:30:00']),
                    ('15min', ['2025-02-03 00:30:00']),
                ]:
                    result = pd.read_csv(folder / f'datasets/{device}_consumption_{resolution}.csv')
                    self.assertEqual(list(result), FINAL_COLUMNS)
                    gap = result.set_index('time_utc').loc[times]
                    self.assertTrue(gap[['power_w', 'energy_wh']].isna().all().all())
                    self.assertTrue(gap['has_incomplete_input'].all())
                    self.assertAlmostEqual(result['energy_wh'].sum(), 300)
                    known = result.loc[result['power_w'].notna()]
                    self.assertTrue(known['power_w'].eq(600).all())
                cleaned = pd.read_csv(folder / f'cleaned/{device}_emonio_cleaned.csv')
                self.assertEqual(len(cleaned), 1)
                self.assertTrue(cleaned[['power_w', 'energy_wh']].isna().all().all())
        outputs = tree_snapshot(silver)
        run_single_consumers_pipeline(str(bronze), str(silver))
        self.assertEqual(tree_snapshot(silver), outputs)
        self.assertEqual(tree_snapshot(bronze), sources)


class LoggerQuarterPropagationTests(unittest.TestCase):
    def test_repeated_autumn_labels_use_distinct_logger_utc_quarters(self) -> None:
        """The two local 02:15 readings stay distinct in UTC and retain their 150 Wh and 300 Wh logger totals."""
        times = pd.to_datetime(
            [
                '2025-10-26T00:05Z',
                '2025-10-26T00:10Z',
                '2025-10-26T00:15Z',
                '2025-10-26T01:05Z',
                '2025-10-26T01:10Z',
                '2025-10-26T01:15Z',
            ]
        )
        before = utc_frame(
            times,
            [120, np.nan, 240, 240, np.nan, 360],
            energy=[10, np.nan, 20, 20, np.nan, 30],
            flags=[False, True, False] * 2,
        )
        quarters = utc_frame(times[[2, 5]], [180, 300], energy=[30, 50], flags=True)
        with TemporaryDirectory(prefix='energy-pipeline-logger-quarter-') as directory:
            write_emonio(Path(directory) / 'invented.csv', times[[2, 5]], [(0, 0, 600), (0, 0, 1200)])
            filled_quarters = backfill_15min_with_emonio(quarters, directory)
            result = propagate_15min_fill_to_5min(before, filled_quarters)
        assert_allclose(result['power_w'], [600] * 3 + [1200] * 3, rtol=1e-10, atol=1e-9)
        assert_allclose(result['energy_wh'], [50] * 3 + [100] * 3, rtol=1e-10, atol=1e-9)
        self.assertEqual(result['time_utc'].tolist(), list(times))
        self.assertEqual(result['time_local'].dt.strftime('%H:%M').tolist(), ['02:05', '02:10', '02:15'] * 2)


class MixedFillPipelineTests(unittest.TestCase):
    def test_real_files_save_full_logger_quarter_in_both_resolutions_for_every_device(self) -> None:
        """Each device output saves three 50 Wh slots from a 600 W logger quarter."""
        with TemporaryDirectory(prefix='energy-pipeline-mixed-fill-') as directory:
            root = Path(directory)
            bronze, silver = root / 'bronze', root / 'silver'
            times = pd.date_range('2025-02-03T00:00:30Z', periods=30, freq='30s')
            # A180s source gap exceeds every device's interpolation limit, inside slot1.
            keep = ~((times >= times[3]) & (times <= times[7]))
            powers = pd.Series([360] * 10 + [120] * 10 + [240] * 10)
            for device in DEVICES:
                write_ds(
                    bronze / device / 'platform_data' / 'invented.csv',
                    times[keep],
                    **{'root.egy_watt': powers[keep].tolist(), 'root.egy_watt_a': 0, 'root.egy_watt_b': 0},
                )
                write_emonio(bronze / device / 'emonio_data' / 'invented.csv', [times[-1]], [(0, 0, 600)])
            inputs = tree_snapshot(bronze)
            run_single_consumers_pipeline(str(bronze), str(silver))
            for device in DEVICES:
                with self.subTest(device=device):
                    folder = silver / device / 'datasets'
                    five = pd.read_csv(folder / f'{device}_consumption_5min.csv')
                    quarter = pd.read_csv(folder / f'{device}_consumption_15min.csv')
                    self.assertEqual(list(five), FINAL_COLUMNS)
                    self.assertEqual(list(quarter), FINAL_COLUMNS)
                    assert_allclose(five['power_w'], [600] * 3, rtol=1e-10, atol=1e-9)
                    assert_allclose(five['energy_wh'], [50] * 3, rtol=1e-10, atol=1e-9)
                    assert_allclose(quarter['energy_wh'], [150], rtol=1e-10, atol=1e-9)
                    assert_allclose(quarter['power_w'], [600], rtol=1e-10, atol=1e-9)
                    self.assertFalse(five['has_incomplete_input'].any())
                    self.assertFalse(quarter['has_incomplete_input'].any())
                    self.assertEqual(quarter['time_utc'].tolist(), five['time_utc'].iloc[[-1]].tolist())
            outputs = tree_snapshot(silver)
            run_single_consumers_pipeline(str(bronze), str(silver))
            self.assertEqual(tree_snapshot(silver), outputs)
            self.assertEqual(tree_snapshot(bronze), inputs)


if __name__ == '__main__':
    unittest.main()
