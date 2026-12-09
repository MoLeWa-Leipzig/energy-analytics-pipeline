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

"""Coverage, missing inputs and shares in Gold daily tables."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.gold_transformations.base_tables.consumption_daily import (
    _aggregate_daily_device_consumption,
    _build_gold_consumption_daily,
    _prepare_consumption_daily_input,
)
from support import labels as display
from support.gold_fixtures import gold_frame, gold_test_paths


class DailyConsumptionCoverageTests(unittest.TestCase):
    def test_full_day_shortfall_flags_a_day_that_passed_silver(self) -> None:
        source = pd.DataFrame(
            {
                'time_local': pd.date_range('2025-01-01 00:05', periods=288, freq='5min'),
                'device': display.HEAT_PUMP,
                'energy_wh': 10.0,
                'has_incomplete_input': [True] * 37 + [False] * 251,
                'is_low_coverage_day': False,
            }
        )

        result = _aggregate_daily_device_consumption(_prepare_consumption_daily_input(source)).iloc[0]

        self.assertEqual(result['n_samples'], 251)
        self.assertAlmostEqual(result['energy_coverage_ratio'], 251 / 288)
        self.assertTrue(bool(result['is_low_coverage_day']))


class ZeroSiteShareTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-zero-share-')))
        stack.enter_context(gold_test_paths(self.root))

    def test_positive_zero_unknown_and_absent_site_days_keep_distinct_meanings(self) -> None:
        """Normal fractions/zero numerators stay valid; zero/unknown/absent totals are NA."""
        frames = []
        for date, rows in [
            (
                '2025-01-06',
                [
                    (display.SITE_TOTAL, 2000),
                    (display.EV_CHARGER, 1000),
                    (display.HEAT_PUMP, 0),
                    (display.COMPRESSOR, 500),
                ],
            ),
            (
                '2025-01-07',
                [(display.SITE_TOTAL, 0), (display.EV_CHARGER, 0), (display.HEAT_PUMP, 0), (display.COMPRESSOR, 0)],
            ),
            ('2025-01-08', [(display.SITE_TOTAL, np.nan), (display.EV_CHARGER, 1000)]),
            ('2025-01-09', [(display.EV_CHARGER, 1000)]),
        ]:
            frames.extend(gold_frame([date + ' 12:00'], device=device, energy=wh) for device, wh in rows)
        source = pd.concat(frames, ignore_index=True)
        before = source.copy(deep=True)
        daily = _build_gold_consumption_daily(source)
        normal = daily.loc[daily['date'].eq(pd.Timestamp('2025-01-06'))].set_index('device')
        expected = {
            display.SITE_TOTAL: 1,
            display.EV_CHARGER: 0.5,
            display.HEAT_PUMP: 0,
            display.COMPRESSOR: 0.25,
            display.COMPRESSOR_RESIDUE: 0.75,
            display.EV_RESIDUE: 0.5,
            display.HEAT_PUMP_RESIDUE: 1,
            display.ALL_RESIDUE: 0.25,
        }
        self.assertEqual(set(normal.index), set(expected))
        for device, fraction in expected.items():
            self.assertEqual(normal.loc[device, 'share_of_total'], fraction)
        for date in ['2025-01-07', '2025-01-08', '2025-01-09']:
            self.assertTrue(daily.loc[daily['date'].eq(pd.Timestamp(date)), 'share_of_total'].isna().all())
        zero_day = daily.loc[daily['date'].eq(pd.Timestamp('2025-01-07'))]
        self.assertTrue(zero_day['daily_kwh'].eq(0).all())
        unknown = daily.loc[daily['date'].eq(pd.Timestamp('2025-01-08'))].set_index('device')
        self.assertTrue(pd.isna(unknown.loc[display.SITE_TOTAL, 'daily_kwh']))
        self.assertEqual(unknown.loc[display.SITE_TOTAL, 'n_samples'], 0)
        absent = daily.loc[daily['date'].eq(pd.Timestamp('2025-01-09'))]
        self.assertEqual(absent['device'].tolist(), [display.EV_CHARGER])
        assert_frame_equal(source, before)


if __name__ == '__main__':
    unittest.main()
