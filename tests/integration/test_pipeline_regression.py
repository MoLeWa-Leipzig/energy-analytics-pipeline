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

"""Silver and Gold commands, CSV outputs and failure handling with invented inputs."""

import shutil
import unittest
from pathlib import Path

import pandas as pd
from numpy.testing import assert_allclose

from support import labels as display
from support.consumer_fixtures import DEVICES, FINAL_COLUMNS
from support.contract_manifest import GOLD_MANIFEST
from support.isolation import isolated_checkout, tree_snapshot
from support.pipeline_fixtures import launch_module, write_bronze_smoke


class PipelineRegressionTests(unittest.TestCase):
    def run_module(self, checkout: Path, module: str) -> None:
        result = launch_module(checkout, module, checkout.parent)
        self.assertEqual(result.returncode, 0, f'{module}\n{result.stdout}\n{result.stderr}')

    def assert_sources_preserved(self, checkout: Path, before: dict[str, str]) -> None:
        # Staged main input and empty optional helper directories are legitimate additions.
        after = tree_snapshot(checkout / 'data')
        for relative, digest in before.items():
            self.assertEqual(after.get(relative), digest, relative)

    def assert_silver(self, checkout: Path) -> None:
        silver = checkout / 'data/silver'
        solar = pd.read_csv(silver / 'solar_plants/total/datasets/wide_format/solar_total_wide_5min.csv')
        self.assertEqual(len(solar), 12)
        assert_allclose(solar['power_kw'], [3.6] * 11 + [float('nan')], rtol=1e-10, atol=1e-9)
        assert_allclose(solar['energy_kwh'], [0.3] * 11 + [float('nan')], rtol=1e-10, atol=1e-9)
        main = pd.read_csv(silver / 'main_consumption/datasets/main_consumption_5min.csv')
        self.assertEqual(main['time_local'].tolist(), [f'2025-02-03 23:{m:02}:00' for m in [5, 10, 15, 20, 25, 30]])
        assert_allclose(main['imported_energy_kwh'], [1] * 3 + [2] * 3, rtol=1e-10, atol=1e-9)
        assert_allclose(main['energy_kwh'], [1.3] * 3 + [2.3] * 3, rtol=1e-10, atol=1e-9)
        self.assertFalse(main['has_interpolated_input'].any())
        self.assertTrue(main['is_low_coverage_day'].all())
        for device, watts, wh in zip(DEVICES, [1200, 2400, 3600], [100, 200, 300]):
            for resolution, count, factor in [('5min', 6, 1), ('15min', 2, 3)]:
                path = silver / 'single_consumers' / device / 'datasets' / f'{device}_consumption_{resolution}.csv'
                frame = pd.read_csv(path)
                self.assertEqual(frame.columns.tolist(), FINAL_COLUMNS)
                self.assertEqual(len(frame), count)
                self.assertFalse(frame['has_incomplete_input'].any())
                # Device coverage counts missing samples within the observed grid.
                self.assertFalse(frame['is_low_coverage_day'].any())
                self.assertTrue(pd.to_datetime(frame['time_utc'], utc=True).is_unique)
                assert_allclose(frame['power_w'], [watts] * count, rtol=1e-10, atol=1e-9)
                assert_allclose(frame['energy_wh'], [wh * factor] * count, rtol=1e-10, atol=1e-9)
        self.assertFalse((silver / 'single_consumers/second_compressor').exists())

    def assert_gold(self, checkout: Path) -> None:
        root = checkout / 'data/gold'
        self.assertEqual({p.relative_to(root).as_posix() for p in root.rglob('*.csv')}, set(GOLD_MANIFEST))
        tables = {}
        for relative, (columns, dates, _) in GOLD_MANIFEST.items():
            # Compare with an independently specified column order.
            frame = pd.read_csv(root / relative, encoding='utf-8')
            self.assertEqual(tuple(frame), columns, relative)
            self.assertFalse(frame.empty, relative)
            for column in dates:
                self.assertFalse(pd.to_datetime(frame[column], errors='coerce').isna().any(), relative)
            tables[relative] = frame
        labels = [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR, display.SITE_TOTAL, display.ALL_RESIDUE]
        daily = tables['base_tables/gold_consumption_daily.csv'].set_index('device')
        assert_allclose(daily.loc[labels, 'daily_kwh'], [0.6, 1.2, 1.8, 10.8, 7.2], rtol=1e-10, atol=1e-9)
        assert_allclose(daily.loc[labels, 'energy_coverage_ratio'], [6 / 288] * 5, rtol=0, atol=1e-12)
        self.assertEqual(daily.loc[labels, 'is_low_coverage_day'].tolist(), [True] * 5)
        self.assertEqual(daily.loc[labels, 'day_type'].tolist(), [display.WORKDAY] * 5)
        comparison_days = tables['base_tables/gold_consumption_comparison_days.csv']
        self.assertEqual(
            comparison_days.to_dict('records'),
            [
                {'date': '2025-02-03', 'is_device_comparison_day': False},
            ],
        )
        # Protect conservation in every native/coarse base output, without prescribing bin internals.
        for resolution in ['5min', '15min', '30min', 'hourly', 'daily']:
            frame = tables[f'base_tables/plain_consumption/gold_plain_device_consumption_{resolution}.csv']
            totals = frame.groupby('device')['energy_kwh'].sum()
            assert_allclose(totals.loc[labels[:4]], [0.6, 1.2, 1.8, 10.8], rtol=1e-10, atol=1e-9)
            self.assertEqual(frame['resolution'].unique().tolist(), [resolution])
        # Profiles are derived from actual persisted native/base inputs.
        for name, column in [
            ('gold_profile_daily', 'avg_daily_energy_kwh'),
            ('gold_profile_classic_month', 'avg_workday_daily_energy_kwh'),
        ]:
            frame = tables[f'profile_tables/{name}.csv'].set_index('device')
            assert_allclose(frame.loc[labels, column], [0.6, 1.2, 1.8, 10.8, 7.2], rtol=1e-10, atol=1e-9)
        for name in ['gold_profile_seasonal_hourly', 'gold_profile_shift_consumption']:
            frame = tables[f'profile_tables/{name}.csv'].set_index('device')
            assert_allclose(frame.loc[labels[:4], 'avg_energy_kwh'], [0.6, 1.2, 1.8, 10.8], rtol=1e-10, atol=1e-9)
        intervals = tables['profile_tables/gold_profile_interval.csv']
        site = intervals.loc[(intervals.device == display.SITE_TOTAL) & (intervals.resolution == '5min')].sort_values(
            'interval_time'
        )
        assert_allclose(site['avg_energy_kwh'], [1.3] * 3 + [2.3] * 3, rtol=1e-10, atol=1e-9)
        rolling = tables['domain_tables/device_statistics/gold_consumption_rolling_30_days.csv'].set_index('device')
        assert_allclose(rolling.loc[labels, 'rolling30_kwh'], [0.6, 1.2, 1.8, 10.8, 7.2], rtol=1e-10, atol=1e-9)
        for name in ['gold_utilisation_daily', 'gold_variability_daily']:
            frame = tables[f'domain_tables/device_statistics/{name}.csv']
            self.assertEqual(len(frame), 3)
            self.assertTrue(frame['utilisation_rate'].eq(1).all())
            assert_allclose(frame['power_coverage_ratio'], [6 / 288] * 3, rtol=0, atol=1e-12)
        for kind, values in [('total', [15.6, 27.6]), ('imported', [12, 24])]:
            frame = tables[
                f'domain_tables/peak_analytics/gold_consumption_peak_classification_{kind}_power_kw_15min.csv'
            ]
            assert_allclose(frame['avg_power_kw'], values, rtol=1e-10, atol=1e-9)
            self.assertEqual(frame['is_max_peak'].tolist(), [False, True])
            self.assertFalse(frame['has_incomplete_input'].any())
            self.assertTrue(frame['day_type'].eq(display.WORKDAY).all())
        comparison = tables['domain_tables/peak_analytics/gold_consumption_peak_classification_by_device_15min.csv']
        self.assertEqual(len(comparison), 10)
        self.assertEqual(set(comparison.device), {*labels[:4], display.SOLAR_PV})
        self.assertFalse(comparison['has_incomplete_total_input'].any())
        self.assertTrue(comparison['day_type'].eq(display.WORKDAY).all())
        event = tables['domain_tables/ev_charging/gold_ev_charging_events.csv']
        self.assertEqual(event['event_id'].tolist(), ['ev_charger_20250203T230500'])
        assert_allclose(
            event.iloc[0][['energy_kwh', 'pv_alignment_kwh', 'duration_min']].astype(float),
            [0.6, 0.6, 30],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertFalse(event['has_missing_pv_data'].any())
        hp = tables['domain_tables/heat_pump_pv_alignment/gold_hp_pv_alignment_daily.csv'].iloc[0]
        # PV has eleven measured slots; HP has six. Daily PV covers its entire observed date.
        assert_allclose(
            hp[
                [
                    'hp_daily_kwh',
                    'pv_daily_kwh',
                    'hp_kwh_during_pv',
                    'hp_kwh_outside_pv',
                    'hp_kwh_pv_unknown',
                    'hp_alignment_ratio',
                ]
            ].astype(float),
            [1.2, 3.3, 1.2, 0, 0, 1],
            rtol=1e-10,
            atol=1e-9,
        )
        assert_allclose(
            hp[['hp_coverage_ratio', 'pv_coverage_ratio']].astype(float), [6 / 288, 11 / 288], rtol=0, atol=1e-12
        )

    def test_silver_to_gold_replay(self) -> None:
        """Both layer defaults compose correctly and replay identical artifacts."""
        with isolated_checkout() as checkout:
            write_bronze_smoke(checkout)
            before = tree_snapshot(checkout / 'data')
            for module in ['src.silver_transformations.main', 'src.gold_transformations.main']:
                self.run_module(checkout, module)
            self.assert_silver(checkout)
            self.assert_gold(checkout)
            silver = tree_snapshot(checkout / 'data/silver')
            gold = tree_snapshot(checkout / 'data/gold')
            for module in ['src.silver_transformations.main', 'src.gold_transformations.main']:
                self.run_module(checkout, module)
            self.assertEqual(tree_snapshot(checkout / 'data/silver'), silver)
            self.assertEqual(tree_snapshot(checkout / 'data/gold'), gold)
            self.assert_sources_preserved(checkout, before)
            self.assertFalse((checkout.parent / 'data').exists())
            self.assertFalse((checkout / '.env').exists())

    def test_partial_silver_rerun_keeps_earlier_device_tables_for_gold(self) -> None:
        """A skipped device keeps its tables while another device can be regenerated."""
        with isolated_checkout() as checkout:
            write_bronze_smoke(checkout)
            silver_module = 'src.silver_transformations.main'
            self.run_module(checkout, silver_module)
            self.assert_silver(checkout)

            bronze = checkout / 'data/bronze/single_consumers'
            silver = checkout / 'data/silver/single_consumers'
            earlier_tables = {device: tree_snapshot(silver / device / 'datasets') for device in DEVICES}
            self.assertTrue(all(len(tables) == 2 for tables in earlier_tables.values()))
            shutil.rmtree(bronze / 'ev_charger/platform_data')
            shutil.rmtree(bronze / 'main_compressor')
            shutil.rmtree(silver / 'heatpump_compressor/datasets')
            before = {
                path: digest
                for path, digest in tree_snapshot(checkout / 'data').items()
                if path.startswith(('bronze/', 'lookup/'))
            }

            rerun = launch_module(checkout, silver_module, checkout.parent)
            self.assertEqual(rerun.returncode, 0, rerun.stderr)
            warnings = '\n'.join(line for line in rerun.stderr.splitlines() if line.startswith('WARNING '))
            for detail in (
                'Existing Silver device output',
                '1 of 3',
                'ev_charger (no usable source data)',
                'main_compressor (input folder missing)',
            ):
                self.assertIn(detail, warnings)
            for device, tables in earlier_tables.items():
                self.assertEqual(tree_snapshot(silver / device / 'datasets'), tables, device)

            before_gold = tree_snapshot(silver)
            self.run_module(checkout, 'src.gold_transformations.main')
            self.assert_gold(checkout)
            self.assertEqual(tree_snapshot(silver), before_gold)
            self.assert_sources_preserved(checkout, before)

    def test_solar_skip_survives_full_silver_and_gold_without_using_old_plant_values(self) -> None:
        """A missing plant stays unknown through the real entry points, including a reused destination."""
        for missing_id, missing_source in [('pv1', 'a.csv'), ('pv2', 'nested/b.csv')]:
            with self.subTest(missing_id=missing_id), isolated_checkout() as checkout:
                write_bronze_smoke(checkout)
                solar_module = 'src.silver_transformations.solar_plants.main'
                self.run_module(checkout, solar_module)
                bronze = checkout / 'data/bronze'
                solar = checkout / 'data/silver/solar_plants'
                previous_plant = tree_snapshot(solar / missing_id)
                (bronze / 'solar_plants' / missing_source).unlink()
                sources = tree_snapshot(bronze)
                silver_run = launch_module(checkout, 'src.silver_transformations.main', checkout.parent)
                self.assertEqual(silver_run.returncode, 0, silver_run.stderr)
                self.assertRegex(silver_run.stderr, rf'(?m)^WARNING\s+[^\n]*Skipped {missing_id}\b')
                self.assertIn('Incomplete Solar refresh: wrote 1 of 2 plants', silver_run.stderr)
                self.assertEqual(tree_snapshot(solar / missing_id), previous_plant)
                total = pd.read_csv(solar / 'total/datasets/wide_format/solar_total_wide_5min.csv')
                self.assertEqual(len(total), 12)
                self.assertTrue(total['energy_kwh'].isna().all())
                self.assertTrue(total['has_incomplete_input'].all())
                site = pd.read_csv(checkout / 'data/silver/main_consumption/datasets/main_consumption_5min.csv')
                self.assertEqual(len(site), 6)
                self.assertTrue(site['energy_kwh'].isna().all())
                self.run_module(checkout, 'src.gold_transformations.main')
                gold = checkout / 'data/gold'
                self.assertEqual({p.relative_to(gold).as_posix() for p in gold.rglob('*.csv')}, set(GOLD_MANIFEST))
                for relative, (columns, _, _) in GOLD_MANIFEST.items():
                    self.assertEqual(tuple(pd.read_csv(gold / relative)), columns, relative)
                for relative in (
                    'domain_tables/ev_charging/gold_ev_charging_events.csv',
                    'domain_tables/heat_pump_pv_alignment/gold_hp_pv_alignment_daily.csv',
                ):
                    frame = pd.read_csv(gold / relative)
                    self.assertFalse(frame.empty)
                    self.assertTrue(frame['has_missing_pv_data'].all(), relative)
                after = tree_snapshot(bronze)
                for relative, digest in sources.items():
                    self.assertEqual(after[relative], digest, relative)

                for raw_file in (bronze / 'solar_plants').rglob('*.csv'):
                    raw_file.unlink()
                before_empty_run = tree_snapshot(checkout / 'data')
                empty_run = launch_module(checkout, solar_module, checkout.parent)
                self.assertEqual(empty_run.returncode, 0, empty_run.stderr)
                self.assertIn('No Solar tables produced', empty_run.stderr)
                self.assertNotIn('Finished:', empty_run.stderr)
                self.assertEqual(tree_snapshot(checkout / 'data'), before_empty_run)

    def test_site_no_workbooks_preserves_outputs_and_full_silver_continues(self) -> None:
        """A reported site skip writes nothing; full Silver still runs devices and Gold reads existing paths."""
        for previous_output in (False, True):
            with self.subTest(previous_output=previous_output), isolated_checkout() as checkout:
                write_bronze_smoke(checkout)
                initial_module = (
                    'src.silver_transformations.main'
                    if previous_output
                    else 'src.silver_transformations.solar_plants.main'
                )
                self.run_module(checkout, initial_module)
                (checkout / 'data/bronze/main_consumption/raw/invented.xlsx').unlink()
                before = tree_snapshot(checkout / 'data')
                site_run = launch_module(checkout, 'src.silver_transformations.main_consumption.main', checkout.parent)
                self.assertEqual(site_run.returncode, 0, site_run.stderr)
                self.assertRegex(site_run.stderr, r'(?m)^WARNING\s+[^\n]*No site tables produced')
                self.assertNotIn('Outputs written to:', site_run.stderr)
                self.assertEqual(tree_snapshot(checkout / 'data'), before)

                site = checkout / 'data/silver/main_consumption'
                staged = checkout / 'data/bronze/main_consumption/staged'
                previous_site, previous_staged = tree_snapshot(site), tree_snapshot(staged)
                silver_run = launch_module(checkout, 'src.silver_transformations.main', checkout.parent)
                self.assertEqual(silver_run.returncode, 0, silver_run.stderr)
                self.assertIn('No site tables produced', silver_run.stderr)
                self.assertIn('Silver device refresh complete', silver_run.stderr)
                self.assertEqual(tree_snapshot(site), previous_site)
                self.assertEqual(tree_snapshot(staged), previous_staged)
                if previous_output:
                    self.run_module(checkout, 'src.gold_transformations.main')
                    self.assert_gold(checkout)
                else:
                    self.assertFalse(site.exists())
                    self.assertFalse(staged.exists())
                    gold_run = launch_module(checkout, 'src.gold_transformations.main', checkout.parent)
                    self.assertNotEqual(gold_run.returncode, 0)
                    self.assertIn('main_consumption_5min.csv', gold_run.stderr)

    def assert_device_config_rejected(self, overrides: str, *details: str) -> None:
        for module in ('src.silver_transformations.main', 'src.silver_transformations.single_consumers.main'):
            with self.subTest(module=module, overrides=overrides), isolated_checkout() as checkout:
                write_bronze_smoke(checkout)
                config = checkout / 'src/silver_transformations/single_consumers/config.py'
                with config.open('a', encoding='utf-8') as stream:
                    stream.write(f'\n{overrides}\n')
                previous = checkout / 'data/silver/previous.csv'
                previous.parent.mkdir(parents=True, exist_ok=True)
                previous.write_text('existing output\n')
                before = tree_snapshot(checkout / 'data')
                result = launch_module(checkout, module, checkout.parent)
                self.assertNotEqual(result.returncode, 0)
                error = result.stderr.rstrip().rsplit('\n', 1)[-1]
                self.assertIn('ValueError:', error)
                for detail in details:
                    self.assertIn(detail, error)
                self.assertEqual(tree_snapshot(checkout / 'data'), before)

    def test_invalid_device_dates_stop_both_runners_before_writes(self) -> None:
        for overrides, details in (
            ("START_DATE = 'invalid-date'", ('START_DATE', 'timezone')),
            ("START_DATE = '2025-02-01'", ('START_DATE', 'timezone')),
            (
                "START_DATE = '2025-02-04T00:00:00Z'\nEND_DATE = '2025-02-03T00:00:00Z'",
                ('START_DATE', 'END_DATE'),
            ),
            ("RAW_INVENTORY_START_DATE = 'invalid-date'", ('RAW_INVENTORY_START_DATE', 'timezone')),
        ):
            self.assert_device_config_rejected(overrides, *details)

    def test_invalid_device_fill_settings_stop_both_runners_before_writes(self) -> None:
        self.assert_device_config_rejected(
            "DEVICE_FILL_THRESHOLDS_S.pop('ev_charger', None)", 'DEVICE_FILL_THRESHOLDS_S', 'ev_charger', 'Missing'
        )
        for value in ("'invalid'", "float('nan')", "float('inf')"):
            self.assert_device_config_rejected(
                f"DEVICE_FILL_THRESHOLDS_S['ev_charger'] = {value}", 'DEVICE_FILL_THRESHOLDS_S', 'ev_charger', 'finite'
            )

    def test_invalid_calendar_stops_site_and_full_silver_before_writes(self) -> None:
        for module in ('src.silver_transformations.main_consumption.main', 'src.silver_transformations.main'):
            with self.subTest(module=module), isolated_checkout() as checkout:
                write_bronze_smoke(checkout)
                if module.endswith('main_consumption.main'):
                    self.run_module(checkout, 'src.silver_transformations.solar_plants.main')
                previous = checkout / 'data/silver/main_consumption/datasets/previous.csv'
                previous.parent.mkdir(parents=True, exist_ok=True)
                previous.write_text('existing output\n', encoding='utf-8')
                (checkout / 'data/lookup/calendar_german_holidays.csv').write_text(
                    'holidays\n01/01/2025\ninvalid-date\n', encoding='utf-8'
                )
                before = tree_snapshot(checkout / 'data')
                result = launch_module(checkout, module, checkout.parent)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('ValueError', result.stderr)
                self.assertEqual(tree_snapshot(checkout / 'data'), before)

    def test_gold_missing_solar_reference_stops_before_writes(self) -> None:
        """Missing Solar input leaves fresh and previously populated Gold output untouched."""
        for existing_output in (False, True):
            with self.subTest(existing_output=existing_output), isolated_checkout() as checkout:
                write_bronze_smoke(checkout)
                self.run_module(checkout, 'src.silver_transformations.main')
                if existing_output:
                    previous = checkout / 'data/gold/base_tables/gold_consumption_daily.csv'
                    previous.parent.mkdir(parents=True)
                    previous.write_text('invented previous result', encoding='utf-8')
                solar = checkout / 'data/silver/solar_plants/total/datasets/wide_format/solar_total_wide_5min.csv'
                solar.unlink()
                before = tree_snapshot(checkout / 'data')
                result = launch_module(checkout, 'src.gold_transformations.main', checkout.parent)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('FileNotFoundError', result.stderr)
                self.assertIn(solar.name, result.stderr)
                self.assertNotIn('Finished Gold pipeline', result.stdout + result.stderr)
                self.assertEqual(tree_snapshot(checkout / 'data'), before)

    def test_local_write_failures_surface_at_both_layer_boundaries(self) -> None:
        """E2E-04: A file blocking the destination causes a real OS error in both layers."""
        for layer in ['silver', 'gold']:
            with self.subTest(layer=layer), isolated_checkout() as checkout:
                write_bronze_smoke(checkout)
                if layer == 'gold':
                    self.run_module(checkout, 'src.silver_transformations.main')
                blocked = checkout / 'data' / layer
                blocked.write_text('synthetic blocked destination', encoding='utf-8')
                before = tree_snapshot(checkout / 'data')
                result = launch_module(checkout, f'src.{layer}_transformations.main', checkout.parent)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, 'FileExistsError|NotADirectoryError|OSError')
                self.assertEqual(blocked.read_text(encoding='utf-8'), 'synthetic blocked destination')
                self.assert_sources_preserved(checkout, before)

    def test_gold_domain_missing_daily_table_stops_before_writes(self) -> None:
        """A missing daily base table leaves fresh and existing domain output untouched."""
        for existing_output in (False, True):
            with self.subTest(existing_output=existing_output), isolated_checkout() as checkout:
                write_bronze_smoke(checkout)
                self.run_module(checkout, 'src.silver_transformations.main')
                if existing_output:
                    previous = (
                        checkout
                        / 'data/gold/domain_tables/peak_analytics'
                        / 'gold_consumption_peak_classification_total_power_kw_15min.csv'
                    )
                    previous.parent.mkdir(parents=True)
                    previous.write_text('invented previous result', encoding='utf-8')
                before = tree_snapshot(checkout / 'data')
                result = launch_module(checkout, 'src.gold_transformations.domain_tables.main', checkout.parent)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('FileNotFoundError', result.stderr)
                self.assertIn('gold_consumption_daily.csv', result.stderr)
                self.assertNotIn('Finished Gold domain-table build', result.stdout + result.stderr)
                self.assertEqual(tree_snapshot(checkout / 'data'), before)


if __name__ == '__main__':
    unittest.main()
