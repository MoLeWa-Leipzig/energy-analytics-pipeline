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

"""Site coverage, daylight-saving expansion and persisted quarter totals."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from numpy.testing import assert_allclose

from src.silver_transformations.main_consumption.main import run_main_consumption_pipeline
from support.isolation import tree_snapshot, write_holiday_lookup
from support.main_fixtures import write_main_workbook, write_solar_reference


class SpringMainPipelineTests(unittest.TestCase):
    def test_real_workbook_and_pv_join_keep_correct_labels_quarter_energy_and_replay(self) -> None:
        """The workbook and solar inputs keep the spring gap, retain 24 kWh and produce identical results on replay."""
        with TemporaryDirectory(prefix='energy-pipeline-main-spring-') as temporary:
            root = Path(temporary)
            raw, silver = root / 'raw', root / 'silver'
            workbook = raw / 'invented.xlsx'
            write_main_workbook(
                workbook,
                [
                    ('30.03.2025, 01:15', 12),
                    ('30.03.2025, 01:30', 12),
                    ('30.03.2025, 01:45', 12),
                    ('30.03.2025, 03:00', 24),
                    ('30.03.2025, 03:15', 36),
                ],
            )
            labels = [
                '01:05',
                '01:10',
                '01:15',
                '01:20',
                '01:25',
                '01:30',
                '01:35',
                '01:40',
                '01:45',
                '01:50',
                '01:55',
                '03:00',
                '03:05',
                '03:10',
                '03:15',
            ]
            times = pd.to_datetime(['2025-03-30 ' + label for label in labels])
            solar = write_solar_reference(root / 'solar.csv', times, [0] * 15)
            holiday = write_holiday_lookup(root / 'lookup')
            inputs = {p: p.read_bytes() for p in [workbook, solar, holiday]}
            run_main_consumption_pipeline(str(raw), str(silver), str(solar), str(holiday))
            output = silver / 'datasets'
            five = pd.read_csv(output / 'main_consumption_5min.csv', parse_dates=['time_local', 'time_utc'])
            self.assertEqual(five['time_local'].tolist(), list(times))
            self.assertEqual(
                five['time_utc'].tolist(), list(pd.date_range('2025-03-30 00:05', periods=15, freq='5min'))
            )
            assert_allclose(five['energy_kwh'], [1] * 9 + [2] * 3 + [3] * 3, rtol=1e-10, atol=1e-9)
            self.assertFalse(five['has_interpolated_input'].any())
            expected = {'15min': [3, 3, 3, 6, 9], 'hourly': [13, 11], 'daily': [24], 'weekly': [24], 'monthly': [24]}
            for resolution, energy in expected.items():
                with self.subTest(resolution=resolution):
                    frame = pd.read_csv(output / f'main_consumption_{resolution}.csv', parse_dates=['time_local'])
                    self.assertFalse(frame['time_local'].dt.hour.eq(2).any())
                    assert_allclose(frame['imported_energy_kwh'], energy, rtol=1e-10, atol=1e-9)
                    assert_allclose(frame['energy_kwh'], energy, rtol=1e-10, atol=1e-9)
                    if resolution == '15min':
                        self.assertEqual(
                            frame['time_local'].dt.strftime('%H:%M').tolist(),
                            ['01:15', '01:30', '01:45', '03:00', '03:15'],
                        )
            snapshot = tree_snapshot(silver)
            run_main_consumption_pipeline(str(raw), str(silver), str(solar), str(holiday))
            self.assertEqual(tree_snapshot(silver), snapshot)
            for path, data in inputs.items():
                self.assertEqual(path.read_bytes(), data)


if __name__ == '__main__':
    unittest.main()
