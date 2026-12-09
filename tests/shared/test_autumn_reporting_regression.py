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

"""Gold reporting combines the repeated Berlin autumn hour and preserves totals and profile coverage."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations import io
from src.gold_transformations.domain_tables.device_statistics.usage_patterns import (
    _build_gold_utilisation_daily,
    _build_gold_variability_daily,
)
from src.gold_transformations.domain_tables.ev_charging import _build_gold_ev_charging_events
from src.gold_transformations.domain_tables.heat_pump_pv_alignment import _build_gold_hp_pv_alignment_daily
from src.gold_transformations.reporting_time import sum_autumn_clock_hour
from src.gold_transformations.table_utils import resample_from_15min
from support import labels as display
from support.domain_fixtures import domain_test_paths
from support.gold_fixtures import DEVICE_SPECS, gold_frame, write_main, write_silver_devices


class AutumnReportingTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-autumn-reporting-')))
        stack.enter_context(domain_test_paths(self.root))

    def repeated_hour(self, resolution: str = '5min', watts: float = 1000) -> pd.DataFrame:
        count, divisor = (24, 12) if resolution == '5min' else (8, 4)
        utc = pd.date_range('2025-10-26 00:00', periods=count + 1, freq=resolution, tz='UTC')[1:]
        source = gold_frame(
            utc.tz_convert('Europe/Berlin').tz_localize(None),
            power=[watts] * (count // 2) + [watts * 3] * (count // 2),
            energy=[watts / divisor] * (count // 2) + [watts * 3 / divisor] * (count // 2),
            resolution=resolution,
        )
        source['time_utc'] = utc
        return source

    def test_readers_sum_both_hours_for_every_device_and_resolution(self) -> None:
        for resolution, slots, wh in [('5min', 12, 1000 / 3), ('15min', 4, 1000)]:
            source = self.repeated_hour(resolution)
            write_silver_devices(self.root, {resolution: source.iloc[::-1]})
            result = io.read_all_silver_devices(resolutions=[resolution], including_total=False)
            self.assertNotIn('time_utc', result)
            for _, group in result.groupby('device'):
                self.assertEqual(len(group), slots)
                self.assertTrue(group['time_local'].is_unique)
                assert_allclose(group['power_kw'], 4)
                assert_allclose(group['energy_wh'], wh)
                self.assertAlmostEqual(group['energy_kwh'].sum(), 4)
                self.assertEqual(group['time_local'].max(), pd.Timestamp('2025-10-26 03:00'))
            # Without UTC only equal wall-clock labels can be combined.
            legacy = source.drop(columns='time_utc')
            legacy['time_local'] = pd.date_range('2025-10-26 02:00', periods=slots, freq=resolution).tolist() * 2
            write_silver_devices(self.root, {resolution: legacy})
            result['time_local'] -= pd.Timedelta(resolution)
            assert_frame_equal(io.read_all_silver_devices(resolutions=[resolution], including_total=False), result)

    def test_already_combined_site_and_solar_stay_unchanged(self) -> None:
        times = self.repeated_hour()['time_local'].iloc[-12:]
        main_path = write_main(self.root, times, power=4, energy=1 / 3)
        solar_path = self.root / 'solar.csv'
        solar = gold_frame(times, power=4000, energy=1000 / 3)
        solar.to_csv(solar_path, index=False)
        main_bytes, solar_bytes = main_path.read_bytes(), solar_path.read_bytes()
        site = io.read_silver_total_consumption(main_path)
        pv = io.read_silver_solar(solar_path)
        self.assertEqual(len(site), 12)
        self.assertEqual(len(pv), 12)
        assert_allclose(site['power_kw'], 4)
        assert_allclose(pv['power_kw'], 4)
        self.assertAlmostEqual(site['energy_kwh'].sum(), 4)
        self.assertAlmostEqual(pv['energy_kwh'].sum(), 4)
        self.assertEqual(main_path.read_bytes(), main_bytes)
        self.assertEqual(solar_path.read_bytes(), solar_bytes)

    def test_sum_preserves_missingness_zero_flags_and_other_duplicate_policy(self) -> None:
        times = pd.date_range('2025-10-26 02:00', periods=4, freq='5min')
        source = gold_frame(
            times.append(times),
            power=[np.nan, np.nan, 0, 120, np.nan, 120, 0, 240],
            energy=[np.nan, np.nan, 0, 10, np.nan, 10, 0, 20],
            flags=pd.array([True, True, False, pd.NA, True, False, False, False], dtype='boolean'),
        )
        before = source.copy(deep=True)
        result = sum_autumn_clock_hour(source)
        assert_allclose(result['energy_wh'], [np.nan, 10, 0, 30], equal_nan=True)
        assert_allclose(result['power_w'], [np.nan, 120, 0, 360], equal_nan=True)
        self.assertEqual(result['has_incomplete_input'].iloc[:3].tolist(), [True, True, False])
        self.assertTrue(pd.isna(result['has_incomplete_input'].iloc[3]))
        assert_frame_equal(sum_autumn_clock_hour(result), result)
        assert_frame_equal(source, before)
        ordinary = gold_frame(['2025-01-01 02:00'] * 2, energy=[10, 20])
        assert_frame_equal(sum_autumn_clock_hour(ordinary), ordinary)

    def test_skipped_spring_labels_do_not_add_energy_to_the_previous_hour(self) -> None:
        ends = pd.date_range('2025-03-30 02:00', '2025-03-30 03:00', freq='15min')
        source = gold_frame(ends, power=1000, energy=250, resolution='15min')
        hourly = resample_from_15min(source, '1h', 'hourly')
        self.assertEqual(hourly['time_local'].tolist(), [pd.Timestamp('2025-03-30 01:00')])
        self.assertEqual(hourly['energy_wh'].tolist(), [250])
        self.assertTrue(resample_from_15min(source.iloc[:-1], '1h', 'hourly').empty)

    def test_spring_gap_and_summed_autumn_keep_midnights_and_energy(self) -> None:
        for date, physical_slots, clock_slots, energy in [
            ('2025-03-30', 92, 92, 23),
            ('2025-10-26', 100, 96, 25),
        ]:
            times = pd.date_range(date, periods=physical_slots + 1, freq='15min', tz='Europe/Berlin')[1:]
            source = sum_autumn_clock_hour(gold_frame(times, power=1000, energy=250, resolution='15min'))
            self.assertEqual(len(source), clock_slots)
            daily = resample_from_15min(source, '1D', 'daily')
            self.assertEqual(daily['time_local'].tolist(), [pd.Timestamp(date)])
            self.assertEqual(daily['energy_kwh'].tolist(), [energy])
            hourly = resample_from_15min(source, '1h', 'hourly')
            self.assertEqual(len(hourly), 23 if date == '2025-03-30' else 24)
            self.assertEqual(hourly['energy_kwh'].sum(), energy)
            fold = hourly.loc[hourly['time_local'].dt.hour.eq(2)]
            self.assertEqual(len(fold), 0 if date == '2025-03-30' else 1)
            if not fold.empty:
                self.assertEqual(fold['power_kw'].tolist(), [2])
                self.assertEqual(fold['energy_kwh'].tolist(), [2])

    def test_domains_use_one_clock_grid_without_join_multiplication(self) -> None:
        source = self.repeated_hour(watts=3000)
        write_silver_devices(self.root, {'5min': source})
        devices = io.read_all_silver_devices(including_total=False)
        pv = gold_frame(source['time_local'].iloc[-12:], power=0, energy=0)
        thresholds = {label: 0.5 for _, label, _ in DEVICE_SPECS}
        usage = _build_gold_utilisation_daily(devices, thresholds)
        self.assertEqual(usage['expected_slots'].tolist(), [288] * 3)
        self.assertEqual(usage['active_minutes'].tolist(), [60] * 3)
        variability = _build_gold_variability_daily(devices, thresholds)
        assert_allclose(variability['avg_ramp_rate_kw'], 0)
        ev = devices.loc[devices['device'].eq(display.EV_CHARGER)]
        events = _build_gold_ev_charging_events(ev, pv, {display.EV_CHARGER: 0.5})
        self.assertEqual(events['duration_min'].tolist(), [60])
        assert_allclose(events['energy_kwh'], [12])
        self.assertFalse(events['has_missing_pv_data'].any())
        hp = devices.loc[devices['device'].eq(display.HEAT_PUMP)]
        daily = _build_gold_hp_pv_alignment_daily(hp, pv, device_thresholds_kw={display.HEAT_PUMP: 0.5})
        assert_allclose(daily['hp_daily_kwh'], [12])
        assert_allclose(daily['hp_coverage_ratio'], [12 / 288])
        self.assertFalse(daily['has_missing_pv_data'].any())
