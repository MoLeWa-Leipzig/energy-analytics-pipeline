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

"""Small synthetic files through real solar loaders, transforms and writers."""

import os
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations.io import read_silver_solar
from src.silver_transformations.solar_plants import plant_config
from src.silver_transformations.solar_plants.io import load_plant_power_data_from_folder
from src.silver_transformations.solar_plants.main import run_solar_pipeline
from src.silver_transformations.solar_plants.per_plant_datasets import (
    build_5min_solar_series,
    build_per_plant_resolution_outputs,
)
from src.silver_transformations.solar_plants.total_long_datasets import (
    build_all_total_long_resolutions,
    build_total_long_csv,
)
from src.silver_transformations.solar_plants.total_wide_datasets import build_total_wide_outputs
from support.isolation import tree_snapshot
from support.solar_fixtures import SOLAR_ENV, solar_configuration, solar_frame, write_raw_export, write_smoke_exports


class _SolarCase(unittest.TestCase):
    def setUp(self) -> None:
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-solar-'))).resolve()
        self.stack.enter_context(solar_configuration(self.root))

    def write_plant(self, name: str, times: object, powers: object) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        solar_frame(times, powers, 'time_local').to_csv(path, index=False)
        return path


class SolarConfigurationTests(_SolarCase):
    def test_environment_overrides_file_and_ids_normalise_for_config_keys(self) -> None:
        """Environment precedence and punctuation-normalised keys are explicit."""
        path = self.root / 'synthetic.env'
        path.write_text('\n'.join(f'{key}={value}' for key, value in SOLAR_ENV.items()), encoding='utf-8')
        with (
            patch.dict(os.environ, {'SOLAR_PLANT_PV1_SOURCE_NAME': 'Override A'}),
            patch.object(plant_config, 'PLANT_CONFIG_ENV_PATH', path),
        ):
            self.assertEqual(plant_config.get_plant_configs()[0].source_name, 'Override A')
        config = {
            'SOLAR_PLANT_IDS': ' roof-a, ',
            'SOLAR_PLANT_ROOF_A_FOLDER_NAME': 'roof',
            'SOLAR_PLANT_ROOF_A_SOURCE_NAME': 'Source roof',
            'SOLAR_PLANT_ROOF_A_DISPLAY_LABEL': 'Roof Ä',
        }
        with solar_configuration(self.root, config):
            result = plant_config.get_plant_configs()
        self.assertEqual([(p.plant_id, p.source_name) for p in result], [('roof-a', 'Source roof')])

    def test_missing_or_empty_required_setting_fails_before_pipeline_outputs(self) -> None:
        """Missing required configuration cannot publish a pipeline result."""
        for key in SOLAR_ENV:
            invalid_values = (None, '', ' \t ', ' , , ') if key == 'SOLAR_PLANT_IDS' else (None, '', ' \t ')
            for value in invalid_values:
                settings = dict(SOLAR_ENV)
                if value is None:
                    del settings[key]
                else:
                    settings[key] = value
                with self.subTest(key=key, value=value), solar_configuration(self.root, settings):
                    output = self.root / 'not-created'
                    with self.assertRaisesRegex(ValueError, key):
                        run_solar_pipeline(str(self.root / 'raw'), str(output))
                    self.assertFalse(output.exists())


class SolarRawLoadingTests(_SolarCase):
    def test_recursive_vendor_exports_units_invalid_rows_and_identical_duplicates(self) -> None:
        """Real vendor-shaped CSVs yield sorted plant-specific values in Wh/W."""
        raw = self.root / 'raw'
        rows = [
            ('2025-01-06 23:10', 'Source A', 2.4),
            ('2025-01-06 23:00', 'Source A', 0),
            ('2025-01-06 23:05', 'Source A', 1.2),
            ('2025-01-06 23:05', 'Source A', 1.2),
            ('2025-01-06 23:00', 'Source B', 2.4),
            ('2025-01-06 23:05', 'Source B', 1.2),
            ('2025-01-06 23:10', 'Unknown source', 99),
            ('not-a-date', 'Source A', 99),
            ('2025-01-06 23:15', 'Source A', 'not-a-number'),
        ]
        write_raw_export(raw / 'nested/export.csv', rows)
        write_raw_export(raw / 'second.csv', [('2025-01-06 23:10', 'Source B', 0)])
        (raw / 'ignore.txt').write_text('Not a CSV export', encoding='utf-8')
        before = tree_snapshot(raw)
        a, b = load_plant_power_data_from_folder(str(raw))
        self.assertEqual(a.columns.tolist(), ['timestamp', 'power_w', 'power_kw', 'energy_wh', 'energy_kwh'])
        self.assertEqual(a['timestamp'].tolist(), list(pd.date_range('2025-01-06 23:00', periods=3, freq='5min')))
        assert_allclose(a['power_w'].tolist(), [0.0, 1200.0, 2400.0], rtol=1e-10, atol=1e-9)
        assert_allclose(a['energy_wh'].tolist(), [0.0, 100.0, 200.0], rtol=1e-10, atol=1e-9)
        assert_allclose(a['energy_kwh'].tolist(), [0.0, 0.1, 0.2], rtol=1e-10, atol=1e-9)
        assert_allclose(b['energy_wh'].tolist(), [200.0, 100.0, 0.0], rtol=1e-10, atol=1e-9)
        self.assertFalse(a['timestamp'].duplicated().any())
        self.assertEqual(tree_snapshot(raw), before)

    def test_unreadable_subfolder_aborts_before_creating_or_replacing_outputs(self) -> None:
        """A partial directory scan must fail while preserving sources and prior output."""
        raw = self.root / 'raw'
        blocked = raw / 'unreadable'
        rows = [('2025-01-06 23:00', 'Source A', 1.2), ('2025-01-06 23:00', 'Source B', 2.4)]
        write_raw_export(raw / 'visible.csv', rows)
        write_raw_export(blocked / 'hidden.csv', rows)
        scandir = os.scandir
        failure = PermissionError(13, 'Synthetic denied scan', str(blocked))

        def scan_folder(path: str):
            if Path(path) == blocked:
                raise failure
            return scandir(path)

        for existing_output in (False, True):
            with self.subTest(existing_output=existing_output):
                output = self.root / f'scan-output-{existing_output}'
                if existing_output:
                    previous = output / 'pv1/datasets/pv1_solar_5min.csv'
                    previous.parent.mkdir(parents=True)
                    previous.write_text('existing output sentinel', encoding='utf-8')
                before = tree_snapshot(self.root)
                # Exercise the real directory walker with a portable OS failure at its scan boundary.
                with patch('os.scandir', side_effect=scan_folder):
                    with self.assertRaises(PermissionError) as caught:
                        run_solar_pipeline(str(raw), str(output))
                self.assertIs(caught.exception, failure)
                self.assertEqual(tree_snapshot(self.root), before)
                self.assertEqual(output.exists(), existing_output)


class SolarFiveMinuteTests(_SolarCase):
    def test_supplements_missing_slots_day_tail_counts_and_written_time_columns(self) -> None:
        """Preserve supplied values, expose gaps and write truthful diagnostics."""
        source = solar_frame(['2025-01-06 23:50', '2025-01-06 23:35', '2025-01-06 23:35'], [1.2, 0.0, 0.0])
        before = source.copy(deep=True)
        output = self.root / 'new/datasets/series.csv'
        count = self.root / 'new/raw_inventory/count.csv'
        result = build_5min_solar_series(str(output), singles_df=source, day_count_file=str(count))
        self.assertEqual(result['timestamp'].tolist(), list(pd.date_range('2025-01-06 23:35', periods=6, freq='5min')))
        self.assertEqual(result['pv_coverage_ratio'].tolist(), [1.0, 0.0, 0.0, 1.0, 0.0, 0.0])
        self.assertEqual(result['has_incomplete_input'].tolist(), [False, True, True, False, True, True])
        assert_allclose(result['energy_wh'].iloc[0], 0.0, rtol=1e-10, atol=1e-9)
        assert_allclose(result['energy_wh'].iloc[3], 100.0, rtol=1e-10, atol=1e-9)
        self.assertTrue(result.loc[[1, 2, 4, 5], ['energy_wh', 'power_w']].isna().all().all())
        counts = pd.read_csv(count)
        self.assertEqual(counts.iloc[:, 0].tolist(), ['2025-01-06'])
        self.assertEqual(counts.iloc[:, 1].tolist(), [2])
        saved = pd.read_csv(output, parse_dates=['time_local', 'time_utc'])
        self.assertNotIn('timestamp', saved.columns)
        self.assertEqual(saved['time_utc'].iloc[0], pd.Timestamp('2025-01-06 22:35'))
        self.assertEqual(saved['time_local'].iloc[-1], pd.Timestamp('2025-01-07 00:00'))
        assert_frame_equal(source, before)

    def test_one_minute_power_uses_right_closed_bins_and_literal_energy(self) -> None:
        """600 W for five minute readings gives 50 Wh, including the right edge."""
        source = pd.DataFrame(
            {
                'timestamp': pd.date_range('2025-01-06 23:00', periods=7, freq='min'),
                'power_w': [0.0, 600, 600, 600, 600, 600, 1200],
            }
        )
        path = self.root / 'minute.csv'
        source.to_csv(path, index=False)
        before = path.read_bytes()
        result = build_5min_solar_series(None, input_csv_path=str(path)).set_index('timestamp')
        assert_allclose(
            result.loc['2025-01-06 23:00':'2025-01-06 23:10', 'energy_wh'].tolist(),
            [0.0, 50.0, 20.0],
            rtol=1e-10,
            atol=1e-9,
        )
        assert_allclose(result.loc['2025-01-06 23:05', 'power_w'], 600.0, rtol=1e-10, atol=1e-9)
        assert_allclose(result.loc['2025-01-06 23:10', 'power_w'], 240.0, rtol=1e-10, atol=1e-9)
        assert_allclose(result.loc['2025-01-06 23:05', 'energy_kwh'], 0.05, rtol=1e-10, atol=1e-9)
        self.assertEqual(path.read_bytes(), before)


class SolarAggregationTests(_SolarCase):
    def test_solar_quarters_end_at_the_label_and_match_gold(self) -> None:
        """The noon reading closes the first quarter. The next quarter has a missing slot."""
        times = pd.date_range('2025-02-04 11:50', periods=6, freq='5min')
        path = self.write_plant('plant.csv', times, [0, 0, 3.6, 3.6, None, 3.6])
        wide = build_total_wide_outputs([str(path)], str(self.root / 'wide'))
        quarters = wide['15min']
        self.assertEqual(quarters['time_local'].tolist(), [times[2], times[5]])
        assert_allclose(quarters['energy_kwh'], [0.3, 0.6])
        assert_allclose(quarters['power_kw'], [1.2, 3.6])
        assert_allclose(quarters['pv_coverage_ratio'], [1, 2 / 3])
        self.assertEqual(quarters['has_incomplete_input'].tolist(), [False, True])
        assert_allclose(wide['hourly']['energy_kwh'], [0.3, 0.6])
        assert_allclose(wide['hourly']['pv_coverage_ratio'], [3 / 12, 2 / 12])
        gold = read_silver_solar(self.root / 'wide/solar_total_wide_5min.csv', resolutions=['15min'])
        columns = ['time_local', 'energy_kwh', 'power_kw']
        assert_frame_equal(quarters[columns], gold[columns])

    def test_solar_quarter_across_spring_clock_change(self) -> None:
        times = ['2025-03-30 01:50', '2025-03-30 01:55', '2025-03-30 03:00']
        path = self.write_plant('plant.csv', times, [1.2, 2.4, 3.6])
        quarters = build_per_plant_resolution_outputs(str(path), None)['15min']
        self.assertEqual(quarters['time_local'].tolist(), [pd.Timestamp(times[-1])])
        assert_allclose(quarters['energy_wh'], [600])
        assert_allclose(quarters['pv_coverage_ratio'], [1])

    def test_complete_partial_and_all_missing_periods_at_each_coarser_resolution(self) -> None:
        """Partial energy remains observed energy; all-null periods never become zero."""
        expected_slots = {'15min': 3, 'hourly': 12, 'daily': 288, 'weekly': 2016, 'monthly': 8928}
        for powers, energy, mean_power, valid in (
            ([0.0, 1.2, 2.4], 300.0, 1200.0, 3),
            ([0.0, None, 2.4], 200.0, 1200.0, 2),
            ([None, None, None], None, None, 0),
            ([0.0, 0.0, 0.0], 0.0, 0.0, 3),
        ):
            path = self.write_plant('native.csv', pd.date_range('2025-01-06 23:05', periods=3, freq='5min'), powers)
            result = build_per_plant_resolution_outputs(str(path), None)
            for resolution, denominator in expected_slots.items():
                with self.subTest(powers=powers, resolution=resolution):
                    row = result[resolution].iloc[0]
                    if energy is None:
                        self.assertTrue(pd.isna(row['energy_wh']))
                        self.assertTrue(pd.isna(row['energy_kwh']))
                        self.assertTrue(pd.isna(row['power_w']))
                    else:
                        assert_allclose(row['energy_wh'], energy, rtol=1e-10, atol=1e-9)
                        assert_allclose(row['power_w'], mean_power, rtol=1e-10, atol=1e-9)
                        self.assertAlmostEqual(row['energy_kwh'], energy / 1000, places=12)
                    self.assertAlmostEqual(row['pv_coverage_ratio'], valid / denominator, places=12)
                    self.assertEqual(bool(row['has_incomplete_input']), valid < denominator)


class SolarWideAndLongTests(_SolarCase):
    def test_wholly_missing_plant_keeps_its_identity_and_unknown_total_through_consumers(self) -> None:
        """An empty plant is unknown, not zero or the other plant's production."""
        times = pd.date_range('2025-01-06 23:00', periods=3, freq='5min')
        values = ['energy_wh', 'energy_kwh', 'power_w', 'power_kw']
        resolutions = ('5min', '15min', 'hourly', 'daily', 'weekly', 'monthly')
        for missing_number in (1, 2):
            for header_only in (True, False):
                with self.subTest(missing_number=missing_number, header_only=header_only):
                    case = self.root / f'missing-{missing_number}-{header_only}'
                    paths = [
                        self.write_plant(str(case / f'pv{number}.csv'), times, [0.0, 1.2, 2.4]) for number in (1, 2)
                    ]
                    solar_frame(
                        [] if header_only else times,
                        [] if header_only else [None] * 3,
                        'time_local',
                    ).to_csv(paths[missing_number - 1], index=False)
                    before = {path: path.read_bytes() for path in paths}
                    wide = case / 'wide'
                    build_total_wide_outputs([str(path) for path in paths], str(wide))
                    missing_prefix = f'pv{missing_number}'
                    available_prefix = f'pv{3 - missing_number}'
                    for resolution in resolutions:
                        frame = pd.read_csv(wide / f'solar_total_wide_{resolution}.csv')
                        self.assertEqual(len(frame), {'5min': 3, '15min': 2, 'hourly': 2}.get(resolution, 1))
                        self.assertTrue(frame[values].isna().all().all())
                        self.assertTrue(frame[[f'{missing_prefix}_{v}' for v in values]].isna().all().all())
                        self.assertTrue(frame['has_incomplete_input'].all())
                        self.assertTrue(frame[f'{missing_prefix}_has_incomplete_input'].all())
                        self.assertTrue(frame['pv_coverage_ratio'].eq(0).all())
                        self.assertTrue(frame[f'{missing_prefix}_coverage_ratio'].eq(0).all())
                        self.assertAlmostEqual(frame[f'{available_prefix}_energy_wh'].sum(), 300.0)
                    five = pd.read_csv(wide / 'solar_total_wide_5min.csv')
                    assert_allclose(five[f'{available_prefix}_energy_wh'], [0, 100, 200], rtol=0, atol=1e-9)
                    self.assertTrue(five[f'{available_prefix}_coverage_ratio'].eq(1).all())
                    self.assertFalse(five[f'{available_prefix}_has_incomplete_input'].any())
                    long = build_all_total_long_resolutions(str(wide), str(case / 'long.csv'))
                    self.assertIsNotNone(long)
                    self.assertEqual(len(long), 20)
                    self.assertEqual(set(long['resolution']), set(resolutions))
                    self.assertFalse(long.duplicated(['time_local', 'plant', 'resolution']).any())
                    missing_label = 'Plant Ä' if missing_number == 1 else 'Plant B'
                    absent = long.loc[long['plant'].eq(missing_label)]
                    self.assertEqual(len(absent), 10)
                    self.assertTrue(absent[values].isna().all().all())
                    self.assertTrue(absent['has_incomplete_input'].all())
                    self.assertTrue(absent['pv_coverage_ratio'].eq(0).all())
                    gold_input = read_silver_solar(wide / 'solar_total_wide_5min.csv', resolutions=['5min', '15min'])
                    self.assertEqual(gold_input.groupby('resolution').size().to_dict(), {'5min': 3, '15min': 2})
                    self.assertEqual(
                        gold_input.loc[gold_input['resolution'].eq('15min'), 'time_local'].tolist(),
                        [pd.Timestamp('2025-01-06 23:00'), pd.Timestamp('2025-01-06 23:15')],
                    )
                    self.assertTrue(gold_input[values].isna().all().all())
                    for path in paths:
                        self.assertEqual(path.read_bytes(), before[path])

    def test_wide_to_long_keeps_values_labels_quality_and_all_resolution_keys(self) -> None:
        """Long tables reshape each plant once, without duplicating the fleet total."""
        times = pd.date_range('2025-01-06 23:00', periods=12, freq='5min')
        paths = [self.write_plant('a.csv', times, [1.2] * 12), self.write_plant('b.csv', times, [2.4] * 12)]
        wide = self.root / 'wide'
        build_total_wide_outputs([str(path) for path in paths], str(wide))
        configs = plant_config.get_plant_configs()
        for explicit in (None, configs):
            with self.subTest(explicit=explicit is not None):
                single_path = self.root / 'long/single.csv'
                result = build_total_long_csv(str(wide / 'solar_total_wide_5min.csv'), str(single_path), explicit)
                self.assertEqual(
                    result.columns.tolist(),
                    [
                        'time_local',
                        'time_utc',
                        'energy_wh',
                        'energy_kwh',
                        'power_w',
                        'power_kw',
                        'has_incomplete_input',
                        'pv_coverage_ratio',
                        'plant',
                    ],
                )
                self.assertEqual(len(result), 24)
                self.assertEqual(set(result['plant']), {'Plant Ä', 'Plant B'})
                totals = result.groupby('plant')['energy_wh'].sum()
                assert_allclose([totals['Plant Ä'], totals['Plant B']], [1200.0, 2400.0], rtol=1e-10, atol=1e-9)
                self.assertFalse(result['has_incomplete_input'].any())
                self.assertTrue(result['pv_coverage_ratio'].eq(1.0).all())
                self.assertFalse(result.duplicated(['time_local', 'plant']).any())
                saved = pd.read_csv(single_path, parse_dates=['time_local', 'time_utc'])
                assert_frame_equal(saved, result.reset_index(drop=True))
        combined_path = self.root / 'combined/all.csv'
        combined = build_all_total_long_resolutions(str(wide), str(combined_path), configs)
        self.assertIsNotNone(combined)
        self.assertEqual(len(combined), 44)
        self.assertEqual(
            combined.groupby('resolution').size().to_dict(),
            {'5min': 24, '15min': 10, 'hourly': 4, 'daily': 2, 'weekly': 2, 'monthly': 2},
        )
        for (_, plant), energy in combined.groupby(['resolution', 'plant'])['energy_wh'].sum().items():
            assert_allclose(energy, 1200.0 if plant == 'Plant Ä' else 2400.0, rtol=1e-10, atol=1e-9)
        self.assertFalse(combined.duplicated(['time_local', 'plant', 'resolution']).any())
        self.assertEqual(
            combined[['time_local', 'plant', 'resolution']].values.tolist(),
            combined.sort_values(['time_local', 'plant', 'resolution'])[
                ['time_local', 'plant', 'resolution']
            ].values.tolist(),
        )
        saved = pd.read_csv(combined_path, parse_dates=['time_local', 'time_utc'])
        assert_frame_equal(saved, combined.reset_index(drop=True), check_exact=False, rtol=1e-12, atol=1e-12)


class SolarPipelineIntegrationTests(_SolarCase):
    def test_no_usable_plants_warns_without_changing_any_outputs(self) -> None:
        """Absent roots, empty folders and invalid exports produce no tables or invented time range."""
        for source_case in ('absent', 'empty', 'invalid'):
            for previous_output in (False, True):
                with self.subTest(source_case=source_case, previous_output=previous_output):
                    root = self.root / f'case-{source_case}-{previous_output}'
                    raw, output = root / 'raw', root / 'silver'
                    if previous_output:
                        earlier = root / 'earlier-raw'
                        write_smoke_exports(earlier)
                        run_solar_pipeline(str(earlier), str(output))
                    if source_case != 'absent':
                        raw.mkdir(parents=True)
                    if source_case == 'invalid':
                        write_raw_export(
                            raw / 'invalid.csv', [('bad-date', 'Source A', 1.2), ('bad-date', 'Source B', 2.4)]
                        )
                    before = tree_snapshot(root)
                    with self.assertLogs('energy_pipeline.solar', level='INFO') as logs:
                        run_solar_pipeline(str(raw), str(output))
                    messages = '\n'.join(record.getMessage() for record in logs.records)
                    self.assertIn('Skipped pv1: no usable rows', messages)
                    self.assertIn('Skipped pv2: no usable rows', messages)
                    self.assertIn('No Solar tables produced', messages)
                    self.assertIn('existing outputs are unchanged', messages)
                    self.assertNotIn('Finished:', messages)
                    self.assertEqual(tree_snapshot(root), before)


if __name__ == '__main__':
    unittest.main()
