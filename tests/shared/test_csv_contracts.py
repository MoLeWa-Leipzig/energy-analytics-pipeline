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

"""Silver filenames and Gold CSV schemas, validation and round-trips."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd
from pandas.testing import assert_frame_equal

from src.data_contracts.gold import get_gold_contract, iter_gold_contracts
from src.data_contracts.gold.common import validate_gold_columns
from src.data_contracts.silver import main_consumption, single_consumers, solar
from src.gold_transformations import io
from support.contract_manifest import GOLD_MANIFEST


def sample_row(columns: tuple[str, ...], dates: tuple[str, ...]) -> pd.DataFrame:
    """Literal interface values, not reference calculations from a table builder."""
    labels = {
        'device': 'Wärmepumpe',
        'weekday_str': 'Mo',
        'month_str': 'Mär',
        'season': 'Frühling',
        'day_type': 'Werktag',
        'shift': 'Frühschicht',
        'resolution': '5min',
        'interval_time': '06:15:00',
        'peak_level': 'normal',
        'event_id': 'EV-example-001',
    }
    flags = {
        'has_incomplete_input',
        'is_device_comparison_day',
        'is_low_coverage_day',
        'has_interpolated_input',
        'is_max_peak',
        'has_missing_pv_data',
        'is_workday',
    }
    counts = {
        'weekday': 0,
        'month': 3,
        'year': 2025,
        'season_nr': 2,
        'day_of_season': 3,
        'hour': 6,
        'n_samples': 3,
        'n_intervals': 1,
        'sample_days': 1,
        'month_days': 30,
        'workday_days': 20,
        'weekend_days': 10,
        'switch_count': 0,
        'expected_slots': 288,
        'active_slots': 1,
        'inactive_slots': 0,
    }
    values = {}
    for column in columns:
        if column in dates:
            values[column] = pd.Timestamp('2025-03-03' if column == 'date' else '2025-03-03 06:15')
        elif column in labels:
            values[column] = labels[column]
        elif column in flags:
            values[column] = False
        else:
            values[column] = counts.get(column, 0.25)
    return pd.DataFrame([values], columns=columns)


class SilverInterfaceRegressionTests(unittest.TestCase):
    def test_filename_families_at_every_published_resolution(self) -> None:
        for resolution in ('5min', '15min', 'hourly', 'daily', 'weekly', 'monthly', 'all_resolutions'):
            with self.subTest(resolution=resolution):
                self.assertEqual(
                    main_consumption.main_consumption_filename(resolution), f'main_consumption_{resolution}.csv'
                )
                self.assertEqual(solar.total_solar_wide_filename(resolution), f'solar_total_wide_{resolution}.csv')
                self.assertEqual(solar.total_solar_long_filename(resolution), f'solar_total_long_{resolution}.csv')
                for plant in ('pv1', 'pv2'):
                    self.assertEqual(solar.plant_solar_filename(plant, resolution), f'{plant}_solar_{resolution}.csv')
        self.assertEqual(main_consumption.MAIN_CONSUMPTION_RAW_15MIN_FILE, 'main_consumption_raw_15min.csv')
        self.assertEqual(main_consumption.MAIN_CONSUMPTION_ALL_RESOLUTIONS_FILE, 'main_consumption_all_resolutions.csv')

    def test_literal_column_orders_and_source_labels(self) -> None:
        self.assertEqual(
            main_consumption.MAIN_CONSUMPTION_COMBINED_COLUMNS,
            (
                'time_local time_utc energy_kwh power_kw resolution total_consumption_kwh total_consumption_power_kw '
                'imported_energy_kwh imported_power_kw solar_energy_kwh solar_power_kw exported_energy_kwh '
                'exported_power_kw self_consumed_solar_kwh has_interpolated_input is_low_coverage_day '
                'contains_low_coverage_day'.split()
            ),
        )
        self.assertEqual(
            main_consumption.MAIN_CONSUMPTION_SOLAR_MERGE_COLUMNS,
            (
                'timestamp energy_kwh energy_wh power_kw total_consumption_kwh total_consumption_power_kw imported_energy_kwh '
                'imported_energy_wh imported_power_kw solar_energy_kwh solar_power_kw exported_energy_kwh exported_power_kw '
                'self_consumed_solar_kwh export_mode has_interpolated_input is_low_coverage_day'.split()
            ),
        )
        self.assertEqual(
            main_consumption.MAIN_CONSUMPTION_GOLD_INPUT_COLUMNS,
            'time_local energy_kwh power_kw has_interpolated_input is_low_coverage_day'.split(),
        )
        self.assertEqual(
            solar.SILVER_SOLAR_GOLD_INPUT_COLUMNS, 'time_local power_w power_kw energy_wh energy_kwh'.split()
        )
        self.assertEqual(
            single_consumers.SINGLE_CONSUMER_SILVER_COLUMNS,
            'time_local time_utc power_w energy_wh has_incomplete_input is_low_coverage_day'.split(),
        )
        self.assertEqual(
            single_consumers.SINGLE_CONSUMER_GOLD_INPUT_COLUMNS,
            'time_local energy_wh power_w has_incomplete_input is_low_coverage_day'.split(),
        )
        self.assertEqual(
            single_consumers.SINGLE_CONSUMER_TRANSFORMATION_INPUT_COLUMNS, ['time_utc', 'time_local', 'power_watt_abs']
        )
        self.assertEqual(single_consumers.SINGLE_CONSUMER_MAIN_SOURCE, 'platform_data')
        self.assertEqual(single_consumers.SINGLE_CONSUMER_HELP_SOURCE, 'emonio_data')


class GoldInterfaceRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-contracts-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        root_patch = patch.object(io, 'GOLD_ROOT', self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)

    def test_gold_interfaces_match_reviewed_manifest(self) -> None:
        """The 20 Gold tables match the expected filenames, column order, date fields and aliases."""
        actual = {}
        for contract in iter_gold_contracts():
            key = contract.relative_path().as_posix()
            self.assertNotIn(key, actual, 'Duplicate public output path')
            actual[key] = (contract.columns, contract.date_columns, contract.aliases)
            self.assertTrue(contract.power_bi_facing)
            self.assertLessEqual(set(contract.date_columns), set(contract.columns))
            self.assertEqual(contract.path(self.root), self.root / key)
            self.assertEqual(get_gold_contract(contract.group, contract.name), contract)
        self.assertEqual(len(actual), 20)
        self.assertEqual(actual, GOLD_MANIFEST)
        self.assertEqual(iter_gold_contracts(True), iter_gold_contracts())
        self.assertEqual(iter_gold_contracts(False), ())

    def test_missing_extra_reordered_duplicate_columns_are_rejected(self) -> None:
        for relative, (columns, _, _) in GOLD_MANIFEST.items():
            path = Path(relative)
            contract = get_gold_contract(path.parent.as_posix(), path.stem)
            variants = (
                (columns[:-1], 'Missing columns'),
                ((*columns, 'unexpected'), 'Unexpected columns'),
                ((columns[1], columns[0], *columns[2:]), 'Expected column order'),
                ((*columns, columns[-1]), 'does not match its contract'),
                ((columns[0],), 'Missing columns'),
            )
            for bad_columns, diagnostic in variants:
                with self.subTest(table=relative, columns=bad_columns):
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        validate_gold_columns(pd.DataFrame(columns=bad_columns), contract)
                    with self.assertRaisesRegex(ValueError, path.stem):
                        io.save_gold_table(pd.DataFrame(columns=bad_columns), path.parent.as_posix(), path.stem)
        self.assertEqual(list(self.root.rglob('*')), [], 'Rejected schema produced an output')

    def test_real_csv_roundtrips_every_published_table(self) -> None:
        for relative, (columns, dates, _) in GOLD_MANIFEST.items():
            with self.subTest(table=relative):
                path = Path(relative)
                expected = sample_row(columns, dates)
                before = expected.copy(deep=True)
                io.save_gold_table(expected, path.parent.as_posix(), path.stem)
                self.assertTrue((self.root / relative).is_file())
                self.assertEqual((self.root / relative).read_text().splitlines()[0], ','.join(columns))
                result = io.read_gold_table(path.stem, path.parent.as_posix())
                assert_frame_equal(result, expected, check_exact=False, rtol=1e-12, atol=1e-12)
                assert_frame_equal(expected, before)


if __name__ == '__main__':
    unittest.main()
