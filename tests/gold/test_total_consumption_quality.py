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

"""Keep interpolation provenance separate from incomplete total-consumption inputs."""

import tempfile
import unittest
from pathlib import Path
from typing import Optional

import pandas as pd

from src.gold_transformations.io import (
    _add_silver_total_to_devices,
    _resample_total_consumption_to_15min,
)
from src.silver_transformations.main_consumption.solar_enrichment import (
    _prepare_import_and_solar_df,
    add_imported_total_and_export_columns,
)
from support import labels as display


def _total_rows(times: list[str], *, has_interpolated_input: Optional[list[bool]] = None) -> pd.DataFrame:
    return pd.DataFrame(
        {
            'time_local': pd.to_datetime(times),
            'power_w': [1000.0] * len(times),
            'power_kw': [1.0] * len(times),
            'energy_wh': [1000 / 12] * len(times),
            'energy_kwh': [1 / 12] * len(times),
            'has_interpolated_input': has_interpolated_input
            if has_interpolated_input is not None
            else [False] * len(times),
            'is_low_coverage_day': [False] * len(times),
        }
    )


class TotalConsumptionQualityTests(unittest.TestCase):
    def test_duplicate_solar_timestamps_are_rejected_before_site_alignment(self) -> None:
        imported = pd.DataFrame(
            {'timestamp': ['2025-02-03 12:00'], 'imported_energy_kwh': [1.0], 'imported_power_kw': [12.0]}
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / 'solar.csv'
            pd.DataFrame(
                {'time_local': ['2025-02-03 12:00'] * 2, 'energy_kwh': [0.25, 0.25], 'power_kw': [3.0, 3.0]}
            ).to_csv(path, index=False)
            with self.assertRaisesRegex(ValueError, 'Duplicate Solar timestamps'):
                _prepare_import_and_solar_df(imported, path)

    def test_missing_solar_input_does_not_become_zero_total_consumption(self) -> None:
        imported = pd.DataFrame(
            {
                'timestamp': pd.to_datetime(
                    [
                        '2025-01-01 00:05',
                        '2025-01-01 00:10',
                        '2025-01-01 00:15',
                    ]
                ),
                'imported_energy_kwh': [0.1, 0.1, 0.1],
                'imported_power_kw': [1.2, 1.2, 1.2],
            }
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            solar_path = Path(temp_dir) / 'solar.csv'
            holidays_path = Path(temp_dir) / 'holidays.csv'
            pd.DataFrame(
                {
                    'time_local': ['2025-01-01 00:05', '2025-01-01 00:10'],
                    'energy_kwh': [0.0, None],
                    'power_kw': [0.0, None],
                }
            ).to_csv(solar_path, index=False)
            pd.DataFrame({'holidays': ['2025-01-01']}).to_csv(holidays_path, index=False)

            result = add_imported_total_and_export_columns(imported, solar_path, holidays_csv=holidays_path)

        self.assertEqual(len(result), 3)
        self.assertEqual(result['total_consumption_kwh'].iloc[0], 0.1)
        self.assertTrue(result['solar_energy_kwh'].iloc[1:].isna().all())
        self.assertTrue(result['total_consumption_kwh'].iloc[1:].isna().all())

        total = pd.DataFrame(
            {
                'time_local': result['timestamp'],
                'power_kw': result['total_consumption_power_kw'],
                'energy_kwh': result['total_consumption_kwh'],
                'power_w': result['total_consumption_power_kw'] * 1000,
                'energy_wh': result['total_consumption_kwh'] * 1000,
                'has_interpolated_input': False,
                'is_low_coverage_day': False,
            }
        )
        devices = pd.DataFrame(
            {
                'time_local': [pd.Timestamp('2025-01-01 00:05')],
                'device': ['device'],
                'resolution': ['5min'],
            }
        )
        combined = _add_silver_total_to_devices(devices, total)
        total_rows = combined.loc[combined['device'].eq(display.SITE_TOTAL)]
        self.assertEqual(total_rows['has_incomplete_input'].tolist(), [False, True, True])

    def test_two_of_three_slots_keep_partial_energy_but_flag_incomplete_interval(self) -> None:
        total = _total_rows(['2025-01-01 00:05', '2025-01-01 00:10'])
        total['has_incomplete_input'] = False

        result = _resample_total_consumption_to_15min(total).iloc[0]

        self.assertAlmostEqual(result['energy_kwh'], 2 / 12)
        self.assertTrue(bool(result['has_incomplete_input']))
        self.assertFalse(bool(result['has_interpolated_input']))


if __name__ == '__main__':
    unittest.main()
