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

"""Peak thresholds, input completeness, holiday context and persisted tables."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations.domain_tables.peak_analytics.main import (
    _build_gold_consumption_peak_classification_by_device_15min,
    build_gold_peak_analytics_tables,
)
from src.gold_transformations.domain_tables.peak_analytics.peak_classification_tables import (
    _classify_peak_level,
    _classify_power_intervals,
    build_peak_classification_tables,
)
from support import labels as display
from support.contract_manifest import GOLD_MANIFEST
from support.domain_fixtures import domain_test_paths, write_domain_smoke
from support.gold_fixtures import write_main
from support.isolation import tree_snapshot


class GoldPeakTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-peaks-'))).resolve()
        stack.enter_context(domain_test_paths(self.root))

    def write_peak_source(self, powers: object, *, imported: object = None) -> Path:
        times = pd.date_range('2025-01-06 00:05', periods=len(powers), freq='5min')
        path = write_main(self.root, times, power=powers, energy=0.1, interpolation=[True] + [False] * (len(times) - 1))
        frame = pd.read_csv(path)
        frame['imported_power_kw'] = powers if imported is None else imported
        frame.to_csv(path, index=False)
        return path

    def test_real_csv_right_closed_means_independent_percentiles_year_and_both_series(self) -> None:
        """For complete quarter-hour averages from 0 to 100, the 90th, 95th and 99th percentiles equal 90, 95 and 99."""
        values = np.repeat(np.arange(101), 3)
        path = self.write_peak_source(values, imported=values[::-1])
        frame = pd.read_csv(path)
        outside = pd.DataFrame(
            {
                'time_local': ['2024-12-31 23:55:00', '2026-01-01 00:00:00'],
                'power_kw': [9999, 9999],
                'energy_kwh': [9999, 9999],
                'has_interpolated_input': [False, False],
                'is_low_coverage_day': [False, False],
                'imported_power_kw': [9999, 9999],
            }
        )
        pd.concat([frame, outside], ignore_index=True).to_csv(path, index=False)
        before = path.read_bytes()
        with self.assertLogs('energy_pipeline.gold.peaks.classify', level='DEBUG') as captured:
            build_peak_classification_tables(str(path.parent))
        messages = [record.getMessage() for record in captured.records]
        for column in ('power_kw', 'imported_power_kw'):
            self.assertIn(
                f'Peak input for {column}: kept 303 of 305 rows for analysis year 2025, excluded 2.', messages
            )
        gold = self.root / 'gold/domain_tables/peak_analytics'
        total_name = 'gold_consumption_peak_classification_total_power_kw_15min.csv'
        imported_name = 'gold_consumption_peak_classification_imported_power_kw_15min.csv'
        total = pd.read_csv(gold / total_name)
        imported = pd.read_csv(gold / imported_name)
        for name, result in [(total_name, total), (imported_name, imported)]:
            self.assertEqual(tuple(result), GOLD_MANIFEST['domain_tables/peak_analytics/' + name][0])
            self.assertEqual(len(result), 101)
            self.assertEqual(
                result['peak_level'].value_counts().to_dict(),
                {display.PEAK_NORMAL: 90, display.PEAK_ELEVATED: 5, display.PEAK_HIGH: 4, display.PEAK_VERY_HIGH: 2},
            )
            self.assertEqual(result['has_interpolated_input'].tolist(), [True] + [False] * 100)
            self.assertEqual(
                pd.to_datetime(result['time_local']).tolist(),
                list(pd.date_range('2025-01-06 00:15', periods=101, freq='15min')),
            )
        assert_allclose(total['avg_power_kw'], list(range(101)), rtol=1e-10, atol=1e-9)
        assert_allclose(imported['avg_power_kw'], list(range(100, -1, -1)), rtol=1e-10, atol=1e-9)
        self.assertEqual(total['is_max_peak'].tolist(), [False] * 100 + [True])
        self.assertEqual(imported['is_max_peak'].tolist(), [True] + [False] * 100)
        self.assertEqual(path.read_bytes(), before)

    def test_invalid_peak_csv_values_preserve_existing_classifications(self) -> None:
        gold = self.root / 'gold/domain_tables/peak_analytics'
        gold.mkdir(parents=True)
        for series in ('total', 'imported'):
            (gold / f'gold_consumption_peak_classification_{series}_power_kw_15min.csv').write_text('previous result\n')

        for column, value in (
            ('power_kw', True),
            ('imported_power_kw', True),
            ('imported_power_kw', 'invalid'),
            ('has_interpolated_input', 'invalid'),
        ):
            with self.subTest(column=column, value=value):
                path = self.write_peak_source([1, 2, 3])
                frame = pd.read_csv(path)
                frame[column] = value
                frame.to_csv(path, index=False)
                before = tree_snapshot(self.root)
                with self.assertRaisesRegex(ValueError, column) as error:
                    build_peak_classification_tables(str(path.parent))
                self.assertIn(path.name, str(error.exception))
                self.assertEqual(tree_snapshot(self.root), before)

    def test_threshold_equality_highest_matching_level_and_unknown_are_explicit(self) -> None:
        """Equality belongs to the highest matching >= tier, including tied thresholds."""
        for value, level in [
            (np.nan, display.PEAK_UNKNOWN),
            (89.999, display.PEAK_NORMAL),
            (90, display.PEAK_ELEVATED),
            (94.999, display.PEAK_ELEVATED),
            (95, display.PEAK_HIGH),
            (98.999, display.PEAK_HIGH),
            (99, display.PEAK_VERY_HIGH),
            (100, display.PEAK_VERY_HIGH),
        ]:
            with self.subTest(value=value):
                self.assertEqual(_classify_peak_level(value, 90, 95, 99), level)
        self.assertEqual(_classify_peak_level(5, 5, 5, 5), display.PEAK_VERY_HIGH)
        self.assertEqual(_classify_peak_level(4, 5, 5, 5), display.PEAK_NORMAL)

    def test_comparison_preserves_unequal_contributors_zero_unknown_and_unmatched_classification(self) -> None:
        """Normal intervals and unmatched classification rows survive; incomplete contributions do not."""
        times = pd.date_range('2025-01-06 12:00', periods=3, freq='15min')
        devices = pd.DataFrame(
            {
                'time_local': [times[0], times[0], times[1], times[1]],
                'device': [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR, display.EV_CHARGER],
                'power_kw': [1, 2, 9, 4],
                'has_incomplete_input': [False, False, True, False],
            }
        )
        solar = pd.DataFrame({'time_local': times[:2], 'power_kw': [0, np.nan]})
        classes = pd.DataFrame(
            {
                'time_local': times,
                'total_kw_avg': [10, 20, 30],
                'peak_level': [display.PEAK_NORMAL, display.PEAK_HIGH, display.PEAK_VERY_HIGH],
                'is_max_peak': [False, False, True],
                'day_type': display.WORKDAY,
                'has_incomplete_total_input': False,
            }
        )
        before = [frame.copy(deep=True) for frame in (devices, solar, classes)]
        result = _build_gold_consumption_peak_classification_by_device_15min(devices, solar, classes)
        self.assertEqual(result.groupby('time_local').size().tolist(), [3, 2, 1])
        pv = result.loc[result['device'].eq(display.SOLAR_PV)].set_index('time_local')
        self.assertEqual(pv.loc[times[0], 'device_kw_avg'], 0)
        self.assertTrue(pd.isna(pv.loc[times[1], 'device_kw_avg']))
        contributions = result.loc[result['device'].isin(devices['device'])]
        self.assertEqual(
            contributions.set_index(['time_local', 'device'])['device_kw_avg'].to_dict(),
            {(times[0], display.EV_CHARGER): 1, (times[0], display.HEAT_PUMP): 2, (times[1], display.EV_CHARGER): 4},
        )
        self.assertEqual(result.groupby('time_local')['total_kw_avg'].unique().map(list).tolist(), [[10], [20], [30]])
        last = result.loc[result['time_local'].eq(times[2])].iloc[0]
        self.assertTrue(pd.isna(last['device']))
        self.assertTrue(pd.isna(last['device_kw_avg']))
        self.assertEqual(last['total_kw_avg'], 30)
        self.assertTrue(last['is_max_peak'])
        self.assertTrue(result['weekday_str'].eq(display.WEEKDAYS[0]).all())
        self.assertTrue(result['season'].eq(display.WINTER).all())
        for frame, original in zip((devices, solar, classes), before):
            assert_frame_equal(frame, original)


class PeakCompletenessTests(unittest.TestCase):
    def test_real_gold_runner_saves_appended_flags_and_propagates_total_support(self) -> None:
        """Both site CSVs and the device comparison retain the partial mean of 18 and maximum of 24 on replay."""
        with TemporaryDirectory(prefix='energy-pipeline-peak-quality-files-') as directory:
            root = Path(directory)
            with domain_test_paths(root):
                write_domain_smoke(root)
                path = root / 'silver/main_consumption/datasets/main_consumption_5min.csv'
                frame = pd.read_csv(path)
                frame['power_kw'] = [12, np.nan, 24, 24, 24, 24]
                frame['energy_kwh'] = [1, np.nan, 2, 2, 2, 2]
                frame.to_csv(path, index=False)
                original = tree_snapshot(root / 'silver')
                build_gold_peak_analytics_tables()
                folder = root / 'gold/domain_tables/peak_analytics'
                site = pd.read_csv(folder / 'gold_consumption_peak_classification_total_power_kw_15min.csv')
                imported = pd.read_csv(folder / 'gold_consumption_peak_classification_imported_power_kw_15min.csv')
                comparison = pd.read_csv(folder / 'gold_consumption_peak_classification_by_device_15min.csv')
                self.assertEqual(
                    list(site),
                    [
                        'time_local',
                        'avg_power_kw',
                        'has_interpolated_input',
                        'is_max_peak',
                        'peak_level',
                        'day_type',
                        'has_incomplete_input',
                    ],
                )
                assert_allclose(site['avg_power_kw'], [18, 24], rtol=1e-10, atol=1e-9)
                self.assertEqual(site['has_incomplete_input'].tolist(), [True, False])
                self.assertFalse(imported['has_incomplete_input'].any())
                relative = 'domain_tables/peak_analytics/gold_consumption_peak_classification_by_device_15min.csv'
                self.assertEqual(tuple(comparison.columns), GOLD_MANIFEST[relative][0])
                self.assertEqual(
                    comparison.groupby('time_local')['has_incomplete_total_input'].first().tolist(), [True, False]
                )
                self.assertEqual(comparison.groupby('time_local').size().tolist(), [4, 5])
                outputs = tree_snapshot(root / 'gold')
                build_gold_peak_analytics_tables()
                self.assertEqual(tree_snapshot(root / 'gold'), outputs)
                self.assertEqual(tree_snapshot(root / 'silver'), original)


class EmptyPeakCsvTests(unittest.TestCase):
    def test_real_runner_writes_three_empty_contract_valid_csvs_and_replays_without_phantom_rows(self) -> None:
        """Zero main rows yield three header-only Gold files with exact replay."""
        with TemporaryDirectory(prefix='energy-pipeline-empty-peaks-runner-') as directory:
            root = Path(directory)
            with domain_test_paths(root):
                write_domain_smoke(root)
                main = root / 'silver/main_consumption/datasets/main_consumption_5min.csv'
                pd.read_csv(main).iloc[:0].to_csv(main, index=False)
                sources = {folder: tree_snapshot(root / folder) for folder in ['silver', 'lookup']}
                build_gold_peak_analytics_tables()
                gold = root / 'gold/domain_tables/peak_analytics'
                self.assertEqual(len(list(gold.glob('*.csv'))), 3)
                for series in ['total', 'imported']:
                    frame = pd.read_csv(gold / f'gold_consumption_peak_classification_{series}_power_kw_15min.csv')
                    self.assertTrue(frame.empty)
                    self.assertEqual(
                        list(frame),
                        [
                            'time_local',
                            'avg_power_kw',
                            'has_interpolated_input',
                            'is_max_peak',
                            'peak_level',
                            'day_type',
                            'has_incomplete_input',
                        ],
                    )
                comparison = pd.read_csv(gold / 'gold_consumption_peak_classification_by_device_15min.csv')
                self.assertTrue(comparison.empty)
                self.assertEqual(
                    list(comparison),
                    [
                        'time_local',
                        'device',
                        'device_kw_avg',
                        'total_kw_avg',
                        'peak_level',
                        'is_max_peak',
                        'date',
                        'weekday',
                        'weekday_str',
                        'day_type',
                        'season',
                        'has_incomplete_total_input',
                    ],
                )
                outputs = tree_snapshot(root / 'gold')
                build_gold_peak_analytics_tables()
                self.assertEqual(tree_snapshot(root / 'gold'), outputs)
                self.assertEqual({folder: tree_snapshot(root / folder) for folder in sources}, sources)


class PeakHolidayTests(unittest.TestCase):
    def test_real_csv_whole_local_holiday_weekdays_weekends_and_midnight(self) -> None:
        """The first and last quarter of a configured Tuesday holiday have the same holiday classification."""
        with TemporaryDirectory(prefix='energy-pipeline-peak-holidays-') as directory:
            root = Path(directory)
            with domain_test_paths(root):
                lookup = root / 'lookup/calendar_german_holidays.csv'
                lookup.write_text('holidays\n02/04/2025\n02/08/2025\n')
                ends = pd.to_datetime(
                    [
                        '2025-02-03 12:15',
                        '2025-02-04 00:00',
                        '2025-02-04 23:45',
                        '2025-02-05 00:15',
                        '2025-02-08 12:15',
                        '2025-02-09 12:15',
                    ]
                )
                times = pd.DatetimeIndex([end - pd.Timedelta(minutes=offset) for end in ends for offset in [10, 5, 0]])
                path = write_main(root, times, power=np.repeat([12, 24, 36, 48, 60, 72], 3))
                frame = pd.read_csv(path)
                frame['imported_power_kw'] = np.repeat([6, 12, 18, 24, 30, 36], 3)
                frame.to_csv(path, index=False)
                sources = {p: p.read_bytes() for p in [path, lookup]}
                for column, expected in [
                    ('power_kw', [12, 24, 36, 48, 60, 72]),
                    ('imported_power_kw', [6, 12, 18, 24, 30, 36]),
                ]:
                    with self.subTest(column=column):
                        result = _classify_power_intervals(str(path), column)
                        self.assertEqual(result.index.tolist(), list(ends))
                        self.assertEqual(
                            result['day_type'].tolist(),
                            [
                                display.WORKDAY,
                                display.WEEKEND,
                                display.WEEKEND,
                                display.WORKDAY,
                                display.WEEKEND,
                                display.WEEKEND,
                            ],
                        )
                        assert_allclose(result['avg_power_kw'], expected, rtol=1e-10, atol=1e-9)
                        self.assertEqual(result['is_max_peak'].tolist(), [False] * 5 + [True])
                        self.assertFalse(result['has_incomplete_input'].any())
                self.assertEqual({p: p.read_bytes() for p in sources}, sources)

    def test_missing_or_invalid_calendar_fails_instead_of_silently_labelling_workdays(self) -> None:
        """Missing calendar raises FileNotFoundError; invalid configured dates raise ValueError."""
        with TemporaryDirectory(prefix='energy-pipeline-peak-calendar-failure-') as directory:
            root = Path(directory)
            with domain_test_paths(root):
                path = write_main(root, pd.date_range('2025-02-04 12:05', periods=3, freq='5min'), power=12)
                lookup = root / 'lookup/calendar_german_holidays.csv'
                lookup.unlink()
                with self.assertRaises(FileNotFoundError):
                    _classify_power_intervals(str(path), 'power_kw')
                lookup.write_text('holidays\ninvalid-date\n')
                with self.assertRaises(ValueError):
                    _classify_power_intervals(str(path), 'power_kw')


if __name__ == '__main__':
    unittest.main()
