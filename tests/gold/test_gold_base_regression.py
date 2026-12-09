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

"""Real Silver readers, daily balances and persisted base outputs."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations import io
from src.gold_transformations.base_tables.consumption_daily import build_and_save_gold_consumption_daily
from src.gold_transformations.base_tables.main import build_gold_base_tables
from src.gold_transformations.base_tables.plain_consumption import _build_gold_plain_device_consumption
from src.silver_transformations.main_consumption.resolution_outputs import build_main_consumption_resolution_outputs
from support import labels as display
from support.contract_manifest import GOLD_MANIFEST
from support.gold_fixtures import (
    gold_frame,
    gold_test_paths,
    write_gold_smoke,
    write_silver_devices,
)
from support.isolation import tree_snapshot
from support.main_fixtures import write_solar_reference


class _GoldCase(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-gold-base-'))).resolve()
        stack.enter_context(gold_test_paths(self.root))

    def daily(self, frame: pd.DataFrame) -> pd.DataFrame:
        build_and_save_gold_consumption_daily(frame)
        return io.read_gold_table('gold_consumption_daily', 'base_tables')


class GoldSilverReaderTests(_GoldCase):
    def test_real_device_reader_units_legacy_alias_local_year_and_trial_exclusion(self) -> None:
        """Both Wh spellings retain the three-device local-2025 scope and literal units."""
        times = ['2024-12-31 23:55+01:00', '2025-01-01 00:00+01:00', '2025-12-31 23:55+01:00', '2026-01-01 00:00+01:00']
        source = gold_frame(times, power=[500, 1000, 2000, 3000], energy=[5, 10, 20, 30])
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                write_silver_devices(self.root, {'5min': source}, legacy=legacy)
                trial = self.root / 'silver/single_consumers/second_compressor/datasets'
                trial.mkdir(parents=True, exist_ok=True)
                (trial / 'second_compressor_consumption_5min.csv').write_text('malformed ignored trial\n')
                before = tree_snapshot(self.root / 'silver')
                result = io.read_silver_single_devices()
                self.assertEqual(len(result), 6)
                self.assertEqual(set(result['device']), {display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR})
                for _, group in result.groupby('device'):
                    assert_allclose(group['power_kw'], [2, 3], rtol=1e-10, atol=1e-9)
                    assert_allclose(group['energy_kwh'], [0.02, 0.03], rtol=1e-10, atol=1e-9)
                    self.assertEqual(
                        group['time_local'].tolist(),
                        list(pd.to_datetime(['2025-12-31 23:55', '2026-01-01 00:00'])),
                    )
                self.assertEqual(tree_snapshot(self.root / 'silver'), before)

    def test_invalid_silver_quality_flags_stop_before_gold_writes(self) -> None:
        cases = (
            ('single_consumers/ev_charger/datasets/ev_charger_consumption_5min.csv', 'has_incomplete_input'),
            ('single_consumers/ev_charger/datasets/ev_charger_consumption_5min.csv', 'is_low_coverage_day'),
            ('main_consumption/datasets/main_consumption_5min.csv', 'has_interpolated_input'),
            ('main_consumption/datasets/main_consumption_5min.csv', 'is_low_coverage_day'),
        )
        for relative, column in cases:
            for value in ('invalid', 2):
                with self.subTest(source=relative, column=column, value=value):
                    write_gold_smoke(self.root, dates=('2025-01-06',))
                    source = self.root / 'silver' / relative
                    frame = pd.read_csv(source)
                    frame[column] = frame[column].astype(object)
                    frame.loc[0, column] = value
                    frame.to_csv(source, index=False)
                    previous = self.root / 'gold/base_tables/gold_consumption_daily.csv'
                    previous.parent.mkdir(parents=True, exist_ok=True)
                    previous.write_text('previous result\n')
                    before = tree_snapshot(self.root)
                    with self.assertRaisesRegex(ValueError, column) as error:
                        build_gold_base_tables()
                    self.assertIn(source.name, str(error.exception))
                    self.assertEqual(tree_snapshot(self.root), before)

    def test_silver_readers_reject_text_and_boolean_measurements(self) -> None:
        sources = (
            (
                'single_consumers/ev_charger/datasets/ev_charger_consumption_5min.csv',
                ('power_w', 'energy_wh'),
                io.read_silver_single_devices,
            ),
            (
                'main_consumption/datasets/main_consumption_5min.csv',
                ('power_kw', 'energy_kwh'),
                io.read_silver_total_consumption,
            ),
            ('solar/total_solar_5min.csv', ('power_w', 'power_kw', 'energy_wh', 'energy_kwh'), io.read_silver_solar),
        )
        for relative, columns, read in sources:
            for column in columns:
                for value in ('invalid', True):
                    with self.subTest(source=relative, column=column, value=value):
                        write_gold_smoke(self.root, dates=('2025-01-06',))
                        solar = self.root / 'silver/solar/total_solar_5min.csv'
                        solar.parent.mkdir(parents=True, exist_ok=True)
                        gold_frame(['2025-01-06 06:05', '2025-01-06 06:10']).to_csv(solar, index=False)
                        source = self.root / 'silver' / relative
                        frame = pd.read_csv(source)
                        frame[column] = value
                        frame.to_csv(source, index=False)
                        before = tree_snapshot(self.root)
                        with self.assertRaisesRegex(ValueError, column) as error:
                            read()
                        self.assertIn(source.name, str(error.exception))
                        self.assertEqual(tree_snapshot(self.root), before)


class DailyGoldBalanceTests(_GoldCase):
    def test_device_comparison_uses_shared_days_with_known_energy_and_coverage(self) -> None:
        days = pd.date_range('2025-02-03', periods=7)
        devices = [display.SITE_TOTAL, display.COMPRESSOR, display.HEAT_PUMP, display.EV_CHARGER]
        frames = []
        for index, day in enumerate(days):
            # The second day is exactly three hours short of full coverage.
            times = pd.date_range(day + pd.Timedelta(minutes=5), periods=252 if index == 1 else 288, freq='5min')
            for device, energy in zip(devices, (10000 + 1000 * index, 3000, 2000, 0)):
                if index == 2 and device == display.COMPRESSOR:
                    continue
                if index == 3 and device == display.EV_CHARGER:
                    energy = np.nan
                device_times = times
                if index == 6 and device == display.EV_CHARGER:
                    device_times = times[-6:]
                    energy = 600
                frame = gold_frame(device_times, device=device, energy=energy / len(device_times))
                if device == display.HEAT_PUMP and index in (4, 5):
                    frame['is_low_coverage_day'] = True if index == 4 else pd.NA
                frames.append(frame)
        daily = self.daily(pd.concat(frames, ignore_index=True))
        comparison = io.read_gold_table('gold_consumption_comparison_days', 'base_tables')
        self.assertEqual(comparison['date'].tolist(), days.tolist())
        self.assertEqual(comparison['is_device_comparison_day'].tolist(), [True, True, False, False, False, False, False])

        # Average exactly the same dates in both visuals, including known zero energy.
        selected = daily.merge(comparison.loc[comparison['is_device_comparison_day']], on='date')
        labels = [*devices, display.ALL_RESIDUE]
        per_device = selected.loc[selected['device'].isin(labels)].groupby('device')['daily_kwh']
        self.assertEqual(per_device.count().to_dict(), dict.fromkeys(labels, 2))
        means = per_device.mean()
        assert_allclose(means.loc[labels], [10.5, 3, 2, 0, 5.5], rtol=0, atol=1e-12)
        self.assertAlmostEqual(means[display.SITE_TOTAL], means.loc[labels[1:]].sum())
        # The site trend keeps a valid total even when a device is missing.
        site_day = daily.loc[daily['date'].eq(days[2]) & daily['device'].eq(display.SITE_TOTAL)].iloc[0]
        self.assertAlmostEqual(site_day['daily_kwh'], 12)
        self.assertFalse(site_day['is_low_coverage_day'])

        # Keep the partial EV total and flag its full-day shortfall.
        sparse_day = daily.loc[daily['date'].eq(days[-1])].set_index('device')
        self.assertEqual(sparse_day.loc[display.SITE_TOTAL, 'energy_coverage_ratio'], 1)
        self.assertAlmostEqual(sparse_day.loc[display.EV_CHARGER, 'energy_coverage_ratio'], 6 / 288)
        self.assertAlmostEqual(sparse_day.loc[display.EV_CHARGER, 'daily_kwh'], 0.6)
        self.assertTrue(sparse_day.loc[display.EV_CHARGER, 'is_low_coverage_day'])
        heat_pump = daily.loc[daily['device'].eq(display.HEAT_PUMP)].set_index('date')['is_low_coverage_day']
        self.assertFalse(heat_pump.loc[days[1]])
        self.assertTrue(heat_pump.loc[days[4]])
        self.assertTrue(pd.isna(heat_pump.loc[days[5]]))


class PlainGoldOutputTests(_GoldCase):
    def test_midnight_quarter_stays_in_the_same_hour_and_day_across_silver_and_gold(self) -> None:
        ends = pd.to_datetime(['2025-02-01 00:00', '2025-02-01 00:15'])
        meter = pd.DataFrame({'timestamp': ends, 'power_kw': [12, 24]})
        times = pd.date_range('2025-01-31 23:50', periods=6, freq='5min')
        solar = write_solar_reference(self.root / 'solar.csv', times, [0.0] * 6)
        silver = build_main_consumption_resolution_outputs(
            meter, io.MAIN_CONSUMPTION_SILVER_DATASETS_DIR, self.root / 'lookup/calendar_german_holidays.csv', solar
        )
        five = io.read_silver_total_consumption()
        five['device'] = display.SITE_TOTAL
        five['has_incomplete_input'] = False
        daily = self.daily(five)
        daily = daily.loc[daily['device'].eq(display.SITE_TOTAL)]
        plain = _build_gold_plain_device_consumption(io._resample_total_consumption_to_15min(five), self.root / 'plain')
        self.assertEqual(silver['15min']['time_local'].tolist(), list(ends))
        self.assertEqual(daily['date'].tolist(), list(pd.to_datetime(['2025-01-31', '2025-02-01'])))
        assert_allclose(daily['daily_kwh'], [3, 6])
        for resolution in ('hourly', 'daily'):
            self.assertEqual(plain[resolution]['time_local'].tolist(), silver[resolution]['time_local'].tolist())
            assert_allclose(silver[resolution]['energy_kwh'].astype(float), [3, 6])
            assert_allclose(plain[resolution]['energy_kwh'].astype(float), [3, 6])

    def test_all_five_real_exports_use_native_rows_and_left_closed_calendar_bins(self) -> None:
        """Quarter-hour boundary examples independently specify all coarser sums/means."""
        fifteen = gold_frame(
            pd.to_datetime(['2025-01-31 23:45', '2025-02-01 00:00', '2025-02-01 00:15', '2025-02-01 00:30']),
            power=[120, 240, 360, 480],
            energy=[30, 60, 90, 120],
            resolution='15min',
            flags=[False, True, False, False],
        )
        fifteen.loc[2:, 'is_low_coverage_day'] = True
        five = gold_frame(['2025-01-31 23:35'])
        source = pd.concat([five, fifteen], ignore_index=True).iloc[::-1]
        before = source.copy(deep=True)
        output = self.root / 'plain'
        result = _build_gold_plain_device_consumption(source, output)
        self.assertEqual(set(result), {'5min', '15min', '30min', 'hourly', 'daily'})
        self.assertEqual(len(list(output.glob('*.csv'))), 5)
        for resolution, labels in [
            ('30min', ['2025-01-31 23:30', '2025-02-01 00:00']),
            ('hourly', ['2025-01-31 23:00', '2025-02-01 00:00']),
            ('daily', ['2025-01-31', '2025-02-01']),
        ]:
            frame = pd.read_csv(output / f'gold_plain_device_consumption_{resolution}.csv')
            path = f'base_tables/plain_consumption/gold_plain_device_consumption_{resolution}.csv'
            self.assertEqual(tuple(frame), GOLD_MANIFEST[path][0])
            self.assertEqual(pd.to_datetime(frame['time_local']).tolist(), list(pd.to_datetime(labels, format='mixed')))
            assert_allclose(frame['power_w'], [180, 420], rtol=1e-10, atol=1e-9)
            assert_allclose(frame['energy_wh'], [90, 210], rtol=1e-10, atol=1e-9)
            self.assertEqual(frame['has_incomplete_input'].tolist(), [True, False])
            self.assertEqual(frame['is_low_coverage_day'].tolist(), [False, True])
            self.assertEqual(frame['weekday_str'].tolist(), [display.WEEKDAYS[4], display.WEEKDAYS[5]])
            self.assertEqual(frame['month_str'].tolist(), [display.MONTHS[0], display.MONTHS[1]])
        self.assertEqual(pd.read_csv(output / 'gold_plain_device_consumption_5min.csv')['energy_wh'].tolist(), [10])
        native = pd.read_csv(output / 'gold_plain_device_consumption_15min.csv')
        self.assertEqual(native['energy_wh'].tolist(), [30, 60, 90, 120])
        self.assertEqual(native['time_local'].iloc[1], '2025-02-01 00:00:00')
        self.assertEqual(native['date'].iloc[1], '2025-01-31')
        assert_frame_equal(source, before)


if __name__ == '__main__':
    unittest.main()
