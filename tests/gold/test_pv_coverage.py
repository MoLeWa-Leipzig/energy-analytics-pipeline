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

"""Coverage of PV input to Gold resampling and heat-pump alignment."""

import unittest

import pandas as pd

from src.gold_transformations.domain_tables.heat_pump_pv_alignment import (
    _aggregate_hp_pv_alignment_daily,
    _build_hp_pv_alignment_frame,
    _build_pv_daily_summary,
    _classify_hp_pv_alignment_intervals,
    _prepare_pv_alignment_input,
)


class GoldPvCoverageTests(unittest.TestCase):
    def test_missing_pv_does_not_become_zero_or_count_as_covered(self) -> None:
        source = pd.DataFrame(
            {
                'time_local': ['2025-01-01 12:00', '2025-01-01 12:05', '2025-01-01 12:05'],
                'power_kw': [0.0, 1.0, None],
            }
        )

        prepared = _prepare_pv_alignment_input(source)
        daily = _build_pv_daily_summary(prepared).iloc[0]

        self.assertEqual(prepared['pv_power_kw'].iloc[0], 0.0)
        self.assertTrue(pd.isna(prepared['pv_power_kw'].iloc[1]))
        self.assertFalse(bool(prepared['valid_pv'].iloc[1]))
        self.assertEqual(daily['pv_valid_slots'], 1)
        self.assertAlmostEqual(daily['pv_coverage_ratio'], 1 / 288)

        hp = pd.DataFrame(
            {
                'time_local': pd.to_datetime(['2025-01-01 12:00', '2025-01-01 12:05']),
                'date': [pd.Timestamp('2025-01-01').date()] * 2,
                'power_kw': [1.0, 1.0],
                'hp_energy_kwh': [1 / 12, 1 / 12],
                'hp_is_on': [True, True],
            }
        )
        aligned = _build_hp_pv_alignment_frame(hp, prepared)
        classified = _classify_hp_pv_alignment_intervals(aligned, pv_threshold_kw=0.1)
        self.assertTrue(bool(_aggregate_hp_pv_alignment_daily(classified)['has_missing_pv_data'].iloc[0]))


if __name__ == '__main__':
    unittest.main()
