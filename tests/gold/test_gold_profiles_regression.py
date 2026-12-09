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

"""Independent profiles, calendar context and five real output paths."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations import io
from src.gold_transformations.profile_tables.profile_shift_consumption import (
    build_and_save_gold_profile_shift_consumption,
)
from src.gold_transformations.profile_tables.standard_profiles import (
    _build_gold_profile_classic_month_from_daily,
    _build_gold_profile_daily_from_interval,
    _build_gold_profile_interval,
)
from src.gold_transformations.reporting_time import sum_autumn_clock_hour
from support import labels as display
from support.gold_fixtures import gold_frame, gold_test_paths


def interval_fixture() -> pd.DataFrame:
    """Literal quarter-hour profile rows; other-resolution energy must never count twice."""
    rows = []
    for device, wh in [
        (display.EV_CHARGER, 30),
        (display.HEAT_PUMP, 60),
        (display.COMPRESSOR, 90),
        (display.SITE_TOTAL, 300),
    ]:
        for resolution, energy in [('15min', wh), ('15min', wh), ('5min', 9999), ('hourly', 9999)]:
            rows.append(
                {
                    'device': device,
                    'season': display.WINTER,
                    'day_type': display.WORKDAY,
                    'weekday': 0,
                    'weekday_str': display.WEEKDAYS[0],
                    'resolution': resolution,
                    'avg_energy_kwh': energy / 1000,
                }
            )
    return pd.DataFrame(rows)


def month_fixture() -> pd.DataFrame:
    """Check weekday/weekend support and exclude remainder and site rows from device shares."""
    rows = []
    for device, weekday, weekend in [
        (display.EV_CHARGER, 20, 4),
        (display.HEAT_PUMP, 40, 8),
        (display.COMPRESSOR, 60, 12),
        (display.SITE_TOTAL, 200, 50),
        (display.ALL_RESIDUE, 80, 26),
    ]:
        for day, energy in [(0, weekday - 10), (1, weekday + 10), (5, weekend - 2), (6, weekend + 2)]:
            rows.append({'device': device, 'season': display.WINTER, 'weekday': day, 'avg_daily_energy_kwh': energy})
    return pd.DataFrame(rows)


class _ProfileCase(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-gold-profile-'))).resolve()
        stack.enter_context(gold_test_paths(self.root))


class IntervalProfileTests(_ProfileCase):
    def test_two_dates_literal_means_counts_and_derived_energy_exclude_incomplete_unknown_and_null_power(
        self,
    ) -> None:
        """Two Mondays yield hand means; only 15-minute clean rows feed coarser profiles."""
        times = pd.to_datetime(
            [
                '2025-01-06 06:15',
                '2025-01-06 06:30',
                '2025-01-13 06:15',
                '2025-01-13 06:30',
                '2025-01-06 06:45',
                '2025-01-06 06:50',
                '2025-01-06 06:55',
            ]
        )
        source = gold_frame(
            times,
            power=[120, 240, 360, 480, 5000, np.nan, 900],
            energy=[30, 60, 90, 120, 1250, np.nan, 225],
            resolution='15min',
            flags=pd.array([False, False, False, False, True, False, pd.NA], dtype='boolean'),
        )
        native = gold_frame(['2025-01-06 06:05'], power=120, energy=10)
        source = pd.concat([source, native], ignore_index=True)
        source['has_incomplete_input'] = source['has_incomplete_input'].astype('boolean')
        before = source.copy(deep=True)
        result = _build_gold_profile_interval(source)
        quarter = result.loc[result['resolution'].eq('15min')].sort_values('interval_time')
        self.assertEqual(quarter['interval_time'].tolist(), ['06:15', '06:30'])
        self.assertEqual(quarter['n_samples'].tolist(), [2, 2])
        assert_allclose(quarter['avg_power_w'], [240, 360], rtol=1e-10, atol=1e-9)
        assert_allclose(quarter['avg_energy_wh'], [60, 90], rtol=1e-10, atol=1e-9)
        half = result.loc[result['resolution'].eq('30min')].sort_values('interval_time')
        self.assertEqual(half['interval_time'].tolist(), ['06:00', '06:30'])
        assert_allclose(half['avg_energy_wh'], [60, 90], rtol=1e-10, atol=1e-9)
        hourly = result.loc[result['resolution'].eq('hourly')].iloc[0]
        assert_allclose(hourly[['avg_power_w', 'avg_energy_wh']].astype(float), [300, 150], rtol=1e-10, atol=1e-9)
        self.assertEqual(hourly['n_samples'], 2)
        self.assertEqual(result.loc[result['resolution'].eq('5min'), 'avg_energy_wh'].tolist(), [10])
        assert_frame_equal(source, before)
        keys = ['device', 'resolution', 'weekday', 'interval_time']
        assert_frame_equal(
            result.sort_values(keys).reset_index(drop=True),
            _build_gold_profile_interval(source.iloc[::-1]).sort_values(keys).reset_index(drop=True),
        )


class DailyAndMonthlyProfileTests(_ProfileCase):
    def test_daily_profiles_use_only_quarters_with_independent_shares_and_four_residues(self) -> None:
        """Only two quarter means count; /24 power and measured-device shares exclude total/residues."""
        source = interval_fixture()
        before = source.copy(deep=True)
        result = _build_gold_profile_daily_from_interval(source).set_index('device')
        expected = {
            display.EV_CHARGER: 0.06,
            display.HEAT_PUMP: 0.12,
            display.COMPRESSOR: 0.18,
            display.SITE_TOTAL: 0.6,
            display.COMPRESSOR_RESIDUE: 0.42,
            display.EV_RESIDUE: 0.54,
            display.HEAT_PUMP_RESIDUE: 0.48,
            display.ALL_RESIDUE: 0.24,
        }
        self.assertEqual(set(result.index), set(expected))
        for device, kwh in expected.items():
            assert_allclose(
                result.loc[device, ['avg_daily_energy_kwh', 'avg_daily_power_kw']].astype(float),
                [kwh, kwh / 24],
                rtol=1e-10,
                atol=1e-9,
            )
            self.assertEqual(result.loc[device, 'n_intervals'], 2)
        labels = [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR]
        assert_allclose(
            result.loc[labels, 'devices_total_avg_daily_energy_kwh'].astype(float), [0.36] * 3, rtol=1e-10, atol=1e-9
        )
        assert_allclose(
            result.loc[labels, 'device_share_of_devices_daily_pct'].astype(float),
            [1 / 6, 1 / 3, 1 / 2],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertTrue(
            result.drop(index=labels)[['devices_total_avg_daily_energy_kwh', 'device_share_of_devices_daily_pct']]
            .isna()
            .all()
            .all()
        )
        assert_frame_equal(source, before)

    def test_month_28_days_uses_twenty_weekdays_eight_weekend_days_and_measured_shares(self) -> None:
        """Mean weekdays 20/40/60 and weekends 4/8/12 imply 432/864/1296 kWh in 28 days."""
        source = month_fixture()
        before = source.copy(deep=True)
        result = _build_gold_profile_classic_month_from_daily(source, month_days=28).set_index('device')
        labels = [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR]
        assert_allclose(result.loc[labels, 'profile_month_kwh'], [432, 864, 1296], rtol=1e-10, atol=1e-9)
        assert_allclose(
            result.loc[labels, 'avg_month_daily_energy_kwh'], [432 / 28, 864 / 28, 1296 / 28], rtol=1e-10, atol=1e-9
        )
        assert_allclose(
            result.loc[labels, 'devices_total_profile_month_kwh'].astype(float), [2592] * 3, rtol=1e-10, atol=1e-9
        )
        assert_allclose(
            result.loc[labels, 'device_share_of_devices_month_pct'].astype(float),
            [1 / 6, 1 / 3, 1 / 2],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertTrue(result[['month_days', 'workday_days', 'weekend_days']].eq([28, 20, 8]).all().all())
        assert_allclose(
            result.loc[[display.SITE_TOTAL, display.ALL_RESIDUE], 'profile_month_kwh'],
            [4400, 1808],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertTrue(
            result.loc[[display.SITE_TOTAL, display.ALL_RESIDUE], 'device_share_of_devices_month_pct'].isna().all()
        )
        assert_frame_equal(source, before)


class HourAndShiftProfileTests(_ProfileCase):
    def test_real_shift_exports_preserve_energy_in_96_84_96_reporting_slots(self) -> None:
        """Native 10 Wh readings retain 960/840/1080 Wh on the reporting clock with full coverage."""
        for date, slots, night_wh in [('2025-01-02', 288, 960), ('2025-03-30', 276, 840), ('2025-10-26', 300, 1080)]:
            with self.subTest(date=date):
                frame = sum_autumn_clock_hour(
                    gold_frame(pd.date_range(date, periods=slots, freq='5min', tz='Europe/Berlin'))
                )
                build_and_save_gold_profile_shift_consumption(frame)
                result = io.read_gold_table('gold_profile_shift_consumption', 'profile_tables').set_index('shift')
                assert_allclose(
                    result.loc[[display.EARLY_SHIFT, display.LATE_SHIFT, display.NIGHT_SHIFT], 'avg_energy_wh'],
                    [960, 960, night_wh],
                    rtol=1e-10,
                    atol=1e-9,
                )
                self.assertTrue(result['sample_coverage_ratio'].eq(1).all())
                self.assertTrue(result['sample_days'].eq(1).all())


if __name__ == '__main__':
    unittest.main()
