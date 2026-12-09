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

"""Device exports, logger files, phase cleaning and inventory diagnostics."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose

from src.silver_transformations.single_consumers.cleaning import clean_raw_ds
from src.silver_transformations.single_consumers.io import (
    load_emonio_data,
    read_ds_columns,
)
from src.silver_transformations.single_consumers.raw_inventory import build_exploration_dataset
from support.consumer_fixtures import DEVICES, write_ds, write_emonio
from support.isolation import tree_snapshot


class _ConsumerIOCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-consumer-io-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.raw = self.root / 'raw'
        self.raw.mkdir()
        self.output = self.root / 'output'
        self.output.mkdir()


class PlatformLoaderTests(_ConsumerIOCase):
    def test_csv_and_gzip_projection_sorting_inclusive_cutoffs_and_provenance(self) -> None:
        """UTC window endpoints survive real plain and compressed reads."""
        times = ['2025-01-31T23:59:59Z', '2025-02-01T00:00:00Z', '2026-06-01T00:00:00Z', '2026-06-01T00:00:01Z']
        for suffix in ('.csv', '.csv.gz'):
            path = write_ds(
                self.raw / ('synthetic' + suffix), times[::-1], **{'root.egy_watt': [4, 3, 2, 1], 'unused': 9}
            )
            before = path.read_bytes()
            result = read_ds_columns(path, min_cols=['root.egy_watt'], source_file_column=True)
            self.assertEqual(list(result.columns), ['time', 'root.egy_watt', 'source_file'])
            self.assertEqual(result['time'].tolist(), list(pd.to_datetime(times[1:3], utc=True)))
            self.assertEqual(result['root.egy_watt'].tolist(), [2, 3])
            self.assertEqual(result['source_file'].tolist(), [path.name, path.name])
            self.assertEqual(path.read_bytes(), before)

    def test_no_expected_columns_missing_file_and_corrupt_compression_are_visible(self) -> None:
        """Required source read/schema failures cannot turn into a valid dataset."""
        path = self.raw / 'unrelated.csv'
        pd.DataFrame({'unrelated': [1]}).to_csv(path, index=False)
        with self.assertRaisesRegex(RuntimeError, 'No expected columns.*unrelated.csv'):
            read_ds_columns(path)
        with self.assertRaises(FileNotFoundError):
            read_ds_columns(self.raw / 'missing.csv')
        path = self.raw / 'corrupt.csv.gz'
        path.write_bytes(b'not a gzip stream')
        with self.assertRaises(OSError):
            read_ds_columns(path)


class PhaseCleaningTests(_ConsumerIOCase):
    def source(self, **columns: object) -> Path:
        return write_ds(
            self.raw / 'synthetic.csv', pd.date_range('2025-02-03', periods=4, freq='30s', tz='UTC'), **columns
        )

    def test_signed_phase_reconstruction_drops_and_diagnostics_reconcile(self) -> None:
        """Infer C from signed total; absolute phase sum and rejected rows are independent."""
        self.source(
            **{
                'root.egy_watt': [400, 0, 400, np.nan],
                'root.egy_watt_a': [-100, 0, np.nan, 100],
                'root.egy_watt_b': [200, 0, 200, 200],
            }
        )
        before = tree_snapshot(self.raw)
        result = clean_raw_ds(str(self.raw), str(self.output), 'ev_charger')
        self.assertEqual(result['root.egy_watt_c'].tolist(), [300, 0])
        self.assertEqual(result['power_watt_abs'].tolist(), [600, 0])
        self.assertEqual(result['time_local'].iloc[0], pd.Timestamp('2025-02-03T01:00:00+01:00'))
        self.assertEqual(len(pd.read_csv(self.output / 'ev_charger_missing_phase_rows.csv')), 1)
        self.assertEqual(len(pd.read_csv(self.output / 'ev_charger_missing_total_power_rows.csv')), 1)
        self.assertEqual(len(pd.read_csv(self.output / 'ev_charger_power_mismatches.csv')), 1)
        self.assertEqual(len(pd.read_csv(self.output / 'ev_charger_platform_cleaned.csv')), 2)
        self.assertEqual(tree_snapshot(self.raw), before)

    def test_retained_single_missing_phase_is_reconstructed_and_exported(self) -> None:
        """Opt-in retention reconstructs only the missing-A/B subset with supported totals."""
        self.source(
            **{
                'root.egy_watt': [600, 600, 400, 0],
                'root.egy_watt_a': [np.nan, 100, -100, 0],
                'root.egy_watt_b': [200, np.nan, 200, 0],
            }
        )
        result = clean_raw_ds(str(self.raw), str(self.output), 'ev_charger', drop_ab_nans=False)
        self.assertEqual(result['power_watt_abs'].tolist(), [600, 600, 600, 0])
        reconstructed = pd.read_csv(self.output / 'ev_charger_phase_reconstructed_rows.csv')
        self.assertEqual(len(reconstructed), 2)
        self.assertTrue(reconstructed['power_filled_from_ab_nan'].all())
        self.assertEqual(len(pd.read_csv(self.output / 'ev_charger_missing_phase_rows.csv')), 2)


class EmonioLoaderTests(_ConsumerIOCase):
    def test_real_decimal_separator_signed_phases_utc_and_energy_snapshot(self) -> None:
        """160.5 W average over 15 min gives 40.125 Wh; source bytes survive."""
        path = write_emonio(self.raw / 'synthetic.csv', ['2025-02-03T00:15:00Z', '2025-07-03T00:15:00Z'])
        before = path.read_bytes()
        snapshot = self.output / 'nested' / 'cleaned.csv'
        result = load_emonio_data(str(self.raw), cleaned_output_path=snapshot)
        self.assertEqual(list(result), ['time_utc', 'time_local', 'power_w', 'energy_wh', 'watt_a', 'watt_b', 'watt_c'])
        assert_allclose(result['power_w'], [160.5, 160.5], rtol=1e-10, atol=1e-9)
        assert_allclose(result['energy_wh'], [40.125, 40.125], rtol=1e-10, atol=1e-9)
        self.assertEqual([t.hour for t in result['time_local']], [1, 2])
        self.assertTrue(snapshot.is_file())
        self.assertEqual(pd.read_csv(snapshot)['energy_wh'].tolist(), [40.125, 40.125])
        self.assertEqual(path.read_bytes(), before)

    def test_any_remaining_offgrid_time_rejects_file_with_diagnostic(self) -> None:
        """One off-grid nonmissing timestamp disqualifies the helper file."""
        for times in (['2025-02-03T00:01:00Z'], ['2025-02-03T00:15:00Z', None, '2025-02-03T00:16:00Z']):
            write_emonio(self.raw / 'offgrid.csv', times)
            with self.assertLogs('energy_pipeline.devices.io', level='WARNING') as output:
                result = load_emonio_data(str(self.raw))
            self.assertTrue(result.empty)
            self.assertTrue(any('quarter-hour' in record.getMessage() for record in output.records))


class InventoryDiagnosticsTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-inventory-diagnostics-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_absent_all_null_and_independent_total_columns_do_not_invent_zero_conflicts(self) -> None:
        """Nonzero phases conflict with a measured zero total. An absent or empty total leaves the conflict count at zero."""
        for name, totals, expected_watt, expected_kwh in [
            ('absent', {}, 0, 0),
            ('all_null', {'root.egy_watt': np.nan, 'root.egy_kwh': np.nan}, 0, 0),
            ('watt_only_zero', {'root.egy_watt': 0}, 1, 0),
            ('kwh_only_zero', {'root.egy_kwh': 0}, 0, 1),
        ]:
            with self.subTest(variant=name):
                raw, output = self.root / name / 'raw', self.root / name / 'inventory'
                columns = {
                    f'root.egy_{kind}_{phase}': value
                    for kind in ['watt', 'kwh']
                    for phase, value in [('a', 1), ('b', 2), ('c', 3)]
                }
                columns.update(totals)
                write_ds(raw / 'input.csv.gz', ['2025-02-03T00:00:00Z'], **columns)
                sources = tree_snapshot(raw)
                minimal, inventory = build_exploration_dataset(str(raw), str(output))
                row = pd.read_csv(inventory).iloc[0]
                self.assertEqual(row['err_watt_total_zero_phase_nonzero'], expected_watt)
                self.assertEqual(row['err_kwh_total_zero_phase_nonzero'], expected_kwh)
                self.assertEqual(row['total_watt_non_null'], expected_watt)
                self.assertEqual(row['total_kwh_non_null'], expected_kwh)
                self.assertEqual(row['phase_triplet_any_rows'], 1)
                for kind, known in [('watt', expected_watt), ('kwh', expected_kwh)]:
                    if not known:
                        self.assertTrue(pd.isna(row[f'total_{kind}_first_valid_row']))
                self.assertEqual(len(pd.read_csv(minimal)), 1)
                self.assertEqual(tree_snapshot(raw), sources)

    def test_real_device_inventories_keep_source_row_numbers_after_cutoff_sort_and_replay(self) -> None:
        """The inventory uses original CSV row numbers for first valid power and energy after sorting and filtering."""
        times = ['2025-01-20T08:59:00Z', '2025-01-20T10:00:00Z', '2025-01-20T09:00:00Z', '2025-01-20T09:15:00Z']
        for device in DEVICES:
            with self.subTest(device=device):
                raw, output = self.root / device / 'platform_data', self.root / device / 'raw_inventory'
                columns = {'root.egy_watt': [0, 5, np.nan, 0], 'root.egy_kwh': [0, 6, np.nan, np.nan]}
                columns.update(
                    {
                        f'root.egy_{kind}_{phase}': value
                        for kind in ['watt', 'kwh']
                        for phase, value in [('a', 1), ('b', 2), ('c', 3)]
                    }
                )
                write_ds(raw / 'ordered.csv', times, **columns)
                sources = tree_snapshot(raw)
                minimal, inventory = build_exploration_dataset(str(raw), str(output))
                result = pd.read_csv(minimal)
                self.assertEqual(
                    pd.to_datetime(result['time'], utc=True).tolist(),
                    list(pd.to_datetime([times[2], times[3], times[1]], utc=True)),
                )
                self.assertEqual(result['source_file'].tolist(), ['ordered.csv'] * 3)
                row = pd.read_csv(inventory).iloc[0]
                self.assertEqual(row['rows'], 3)
                self.assertEqual(row['total_watt_first_valid_row'], 3)
                self.assertEqual(row['total_kwh_first_valid_row'], 1)
                self.assertEqual(row['err_watt_total_zero_phase_nonzero'], 1)
                self.assertEqual(row['err_kwh_total_zero_phase_nonzero'], 0)
                self.assertEqual(row['total_watt_non_null'], 2)
                self.assertEqual(row['total_kwh_non_null'], 1)
                self.assertEqual(
                    pd.read_csv(inventory).columns.tolist(),
                    [
                        'rows',
                        'total_watt_non_null',
                        'total_watt_ratio',
                        'total_watt_first_valid_row',
                        'total_kwh_non_null',
                        'total_kwh_ratio',
                        'total_kwh_first_valid_row',
                        'phase_watt_triplet_rows',
                        'phase_watt_triplet_ratio',
                        'phase_kwh_triplet_rows',
                        'phase_kwh_triplet_ratio',
                        'phase_triplet_any_rows',
                        'phase_triplet_any_ratio',
                        'partial_phase_watt_rows',
                        'partial_phase_kwh_rows',
                        'err_watt_total_zero_phase_nonzero',
                        'err_kwh_total_zero_phase_nonzero',
                        'most_present_type',
                        'presence_ranking',
                        'source_file',
                    ],
                )
                outputs = tree_snapshot(output)
                build_exploration_dataset(str(raw), str(output))
                self.assertEqual(tree_snapshot(output), outputs)
                self.assertEqual(tree_snapshot(raw), sources)


if __name__ == '__main__':
    unittest.main()
