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

"""Real workbooks, deterministic expansion and persisted consumption tables."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.silver_transformations.main_consumption.io import load_vattenfall_data
from src.silver_transformations.main_consumption.main import run_main_consumption_pipeline
from src.silver_transformations.main_consumption.resolution_outputs import (
    build_main_consumption_resolution_outputs,
    combine_main_consumption_resolutions,
)
from support import labels as display
from support.isolation import tree_snapshot, write_holiday_lookup
from support.main_fixtures import write_main_workbook, write_solar_reference

COMBINED_COLUMNS = (
    'time_local time_utc energy_kwh power_kw resolution total_consumption_kwh '
    'total_consumption_power_kw imported_energy_kwh imported_power_kw solar_energy_kwh solar_power_kw '
    'exported_energy_kwh exported_power_kw self_consumed_solar_kwh has_interpolated_input '
    'is_low_coverage_day contains_low_coverage_day'
).split()


class _MainCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-main-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.holidays = write_holiday_lookup(self.root / 'lookup')


class MainWorkbookTests(_MainCase):
    def test_real_excel_preamble_header_normalisation_decimal_comma_and_units(self) -> None:
        """Real vendor-shaped Excel yields hand-calculated quarter-hour energy."""
        raw = self.root / 'raw'
        path = raw / 'nested/source.xlsx'
        write_main_workbook(
            path,
            [
                ('06.01.2025, 23:15', '12,0'),
                ('06.01.2025, 23:30', '24,0'),
                ('06.01.2025, 23:45', 0),
                ('07.01.2025, 00:00', '6,0'),
            ],
        )
        before = tree_snapshot(raw)
        result = load_vattenfall_data(str(raw))
        self.assertEqual(result['timestamp'].tolist(), list(pd.date_range('2025-01-06 23:15', periods=4, freq='15min')))
        assert_allclose(result['power_kw'], [12, 24, 0, 6], rtol=1e-10, atol=1e-9)
        assert_allclose(result['energy_kwh'], [3, 6, 0, 1.5], rtol=1e-10, atol=1e-9)
        assert_allclose(result['energy_wh'], [3000, 6000, 0, 1500], rtol=1e-10, atol=1e-9)
        self.assertEqual(result['source_file'].tolist(), ['source.xlsx'] * 4)
        self.assertEqual(tree_snapshot(raw), before)

    def test_malformed_workbook_and_missing_headers_report_source_context(self) -> None:
        """Corrupt exports and absent required headers propagate contextual failures."""
        for label, headers in [
            ('missing-time', ('Wrong', 'Leistung kW')),
            ('missing-power', ('Datum und Zeit', 'Wrong')),
        ]:
            raw = self.root / label
            path = raw / f'{label}.xlsx'
            write_main_workbook(path, [('06.01.2025, 23:15', 12)], headers=headers)
            with self.subTest(label=label), self.assertRaisesRegex(RuntimeError, path.name) as caught:
                load_vattenfall_data(str(raw))
            self.assertIsNotNone(caught.exception.__cause__)
        raw = self.root / 'corrupt'
        raw.mkdir()
        (raw / 'corrupt.xlsx').write_bytes(b'Not an Excel workbook')
        with self.assertRaisesRegex(RuntimeError, 'corrupt.xlsx') as caught:
            load_vattenfall_data(str(raw))
        self.assertIsNotNone(caught.exception.__cause__)

    def test_disjoint_files_and_identical_overlap_preserve_sorted_energy(self) -> None:
        """Nonconflicting overlap collapses without multiplying energy or changing units."""
        raw = self.root / 'raw'
        write_main_workbook(raw / 'z.xlsx', [('06.01.2025, 23:30', 24), ('06.01.2025, 23:45', 6)])
        write_main_workbook(raw / 'nested/a.xlsx', [('06.01.2025, 23:15', 12), ('06.01.2025, 23:30', 24)])
        result = load_vattenfall_data(str(raw))
        self.assertEqual(result['timestamp'].tolist(), list(pd.date_range('2025-01-06 23:15', periods=3, freq='15min')))
        assert_allclose(result['energy_kwh'], [3, 6, 1.5], rtol=1e-10, atol=1e-9)
        self.assertFalse(result['timestamp'].duplicated().any())
        self.assertEqual(result['source_file'].iloc[0], 'a.xlsx')
        self.assertEqual(result['source_file'].iloc[2], 'z.xlsx')


class MainOutputIntegrationTests(_MainCase):
    def source_and_solar(self) -> tuple[pd.DataFrame, Path]:
        source = pd.DataFrame(
            {'timestamp': pd.to_datetime(['2025-01-06 23:15', '2025-01-06 23:30']), 'power_kw': [12.0, 24.0]}
        )
        solar = write_solar_reference(
            self.root / 'solar.csv', pd.date_range('2025-01-06 23:05', periods=6, freq='5min'), [0.1] * 6
        )
        return source, solar

    def test_six_resolution_files_have_independent_energy_means_boundaries_and_quality(self) -> None:
        """Six real outputs retain a 9.6 kWh total and the published combined schema."""
        source, solar = self.source_and_solar()
        before = source.copy(deep=True)
        output = self.root / 'new/datasets'
        report = self.root / 'solar_profile.txt'
        result = build_main_consumption_resolution_outputs(
            source, output, self.holidays, solar, profile_report_path=report
        )
        report_text = report.read_text(encoding='utf-8')
        self.assertEqual(report_text.splitlines()[0], display.SOLAR_PROFILE_REPORT_TITLE)
        self.assertIn(display.WORKDAY, report_text)
        self.assertEqual(set(result), {'5min', '15min', 'hourly', 'daily', 'weekly', 'monthly'})
        expected_energy = {
            '5min': [1.1] * 3 + [2.1] * 3,
            '15min': [3.3, 6.3],
            'hourly': [9.6],
            'daily': [9.6],
            'weekly': [9.6],
            'monthly': [9.6],
        }
        expected_power = {
            '5min': [13.2] * 3 + [25.2] * 3,
            '15min': [13.2, 25.2],
            'hourly': [19.2],
            'daily': [19.2],
            'weekly': [19.2],
            'monthly': [19.2],
        }
        for resolution, frame in result.items():
            with self.subTest(resolution=resolution):
                assert_allclose(frame['energy_kwh'].astype(float), expected_energy[resolution], rtol=1e-10, atol=1e-9)
                assert_allclose(frame['power_kw'].astype(float), expected_power[resolution], rtol=1e-10, atol=1e-9)
                self.assertEqual(len(pd.read_csv(output / f'main_consumption_{resolution}.csv')), len(frame))
        self.assertEqual(
            result['15min']['time_local'].tolist(), list(pd.to_datetime(['2025-01-06 23:15', '2025-01-06 23:30']))
        )
        combined = combine_main_consumption_resolutions(output)
        self.assertEqual(combined.columns.tolist(), COMBINED_COLUMNS)
        self.assertEqual(len(combined), 12)
        self.assertFalse(combined.duplicated(['time_local', 'resolution']).any())
        native = combined['resolution'].eq('5min')
        multi_day = combined['resolution'].isin(['weekly', 'monthly'])
        self.assertTrue(combined.loc[native, 'has_interpolated_input'].eq(False).all())
        self.assertTrue(combined.loc[~multi_day, 'is_low_coverage_day'].eq(True).all())
        self.assertTrue(combined.loc[multi_day, 'contains_low_coverage_day'].eq(True).all())
        self.assertTrue(combined.loc[~native, 'has_interpolated_input'].isna().all())
        self.assertTrue(combined.loc[multi_day, 'is_low_coverage_day'].isna().all())
        self.assertTrue(combined.loc[~multi_day, 'contains_low_coverage_day'].isna().all())
        saved = pd.read_csv(output / 'main_consumption_all_resolutions.csv', parse_dates=['time_local', 'time_utc'])
        expected = combined.assign(time_utc=pd.to_datetime(combined['time_utc']))
        self.assertEqual(
            saved.loc[saved['resolution'].eq('5min'), 'time_utc'].iloc[0], pd.Timestamp('2025-01-06 22:05')
        )
        # CSV blanks and in-memory None both represent an unknown quality flag.
        flags = ['has_interpolated_input', 'is_low_coverage_day', 'contains_low_coverage_day']
        for frame in (saved, expected):
            frame[flags] = frame[flags].astype('boolean')
        assert_frame_equal(saved, expected, check_dtype=False, check_exact=False, rtol=1e-10, atol=1e-9)
        assert_frame_equal(source, before)

    def test_missing_midnight_quarter_stays_blank_and_measured_zero_survives(self) -> None:
        ends = pd.to_datetime(['2025-02-03 23:45', '2025-02-04 00:15'])
        source = pd.DataFrame({'timestamp': ends, 'power_kw': [0.0, 12.0]})
        result = build_main_consumption_resolution_outputs(source, self.root / 'datasets', self.holidays)
        quarters = result['15min'].set_index('time_local')['imported_energy_kwh']
        self.assertEqual(quarters.loc[ends[0]], 0)
        self.assertTrue(pd.isna(quarters.loc[pd.Timestamp('2025-02-04 00:00')]))
        self.assertEqual(quarters.loc[ends[1]], 3)

    def test_weekly_and_monthly_quality_distinguish_true_false_and_unknown(self) -> None:
        january = pd.date_range('2025-01-01 00:15', periods=31 * 96, freq='15min')
        timestamps = january.append(pd.DatetimeIndex(['2025-03-03 00:15']))
        source = pd.DataFrame({'timestamp': timestamps, 'power_kw': 12.0})
        output = self.root / 'datasets'
        build_main_consumption_resolution_outputs(source, output, self.holidays)
        combined = combine_main_consumption_resolutions(output)
        expected = {
            'weekly': {'2024-12-30': None, '2025-01-06': False, '2025-02-03': None, '2025-03-03': True},
            'monthly': {'2025-01-01': False, '2025-02-01': None, '2025-03-01': True},
        }
        for label, periods in expected.items():
            standalone = pd.read_csv(output / f'main_consumption_{label}.csv', parse_dates=['time_local'])
            for frame in (standalone, combined.loc[combined['resolution'].eq(label)]):
                flags = frame.set_index('time_local')['contains_low_coverage_day']
                for date, value in periods.items():
                    with self.subTest(resolution=label, date=date):
                        actual = flags.loc[pd.Timestamp(date)]
                        if value is None:
                            self.assertTrue(pd.isna(actual))
                        else:
                            self.assertEqual(actual, value)

    def test_no_source_rows_warns_and_preserves_staged_tables_and_reports(self) -> None:
        """No workbooks or no valid timestamps means no writes, including on a rerun."""
        _, solar = self.source_and_solar()
        for source_case in ('absent', 'empty-folder', 'empty-workbook', 'invalid-times'):
            for previous_output in (False, True):
                with self.subTest(source_case=source_case, previous_output=previous_output):
                    root = self.root / f'{source_case}-{previous_output}'
                    raw, output = root / 'bronze/raw', root / 'silver'
                    workbook = raw / 'invented.xlsx'
                    if previous_output:
                        write_main_workbook(workbook, [('06.01.2025, 23:15', 12)])
                        run_main_consumption_pipeline(raw, output, solar, self.holidays)
                        workbook.unlink()
                        raw.rmdir()
                    if source_case != 'absent':
                        raw.mkdir(parents=True)
                    if source_case in ('empty-workbook', 'invalid-times'):
                        rows = [] if source_case == 'empty-workbook' else [('invalid-date', 12)]
                        write_main_workbook(workbook, rows)
                    before = tree_snapshot(self.root)
                    with self.assertLogs('energy_pipeline.site', level='INFO') as logs:
                        self.assertIsNone(run_main_consumption_pipeline(raw, output, solar, self.holidays))
                    messages = '\n'.join(record.getMessage() for record in logs.records)
                    self.assertIn('No site tables produced: no source rows with valid timestamps', messages)
                    self.assertIn('existing outputs are unchanged', messages)
                    self.assertNotIn('Outputs written to:', messages)
                    self.assertEqual(tree_snapshot(self.root), before)


if __name__ == '__main__':
    unittest.main()
