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

"""Independent energy balances and hierarchical median expectations."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.silver_transformations.main_consumption.solar_enrichment import (
    _build_total_consumption_profile,
    _estimate_total_from_profile,
    add_imported_total_and_export_columns,
)
from support.isolation import write_holiday_lookup
from support.main_fixtures import imported_frame, write_solar_reference


class EnergyBalanceRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-balance-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.holidays = write_holiday_lookup(self.root / 'lookup')

    def enrich(self, source: pd.DataFrame, solar_energy: list[float], min_samples: int = 3) -> pd.DataFrame:
        solar = write_solar_reference(self.root / 'solar.csv', source['timestamp'].tolist(), solar_energy)
        return add_imported_total_and_export_columns(source, solar, min_samples=min_samples, holidays_csv=self.holidays)

    def training_reference(self) -> pd.DataFrame:
        """Weekday median 4, workday clock median 7, overall median 11 (ten literal proxies)."""
        times = [
            '2025-01-06 12:00',
            '2025-01-13 12:00',
            '2025-01-20 12:00',
            '2025-01-27 12:00',
            '2025-01-07 12:00',
            '2025-01-14 12:00',
            '2025-01-21 12:00',
            '2025-01-10 13:00',
            '2025-01-17 13:00',
            '2025-01-24 13:00',
        ]
        frame = imported_frame(times, [1.0] * 10)
        frame['solar_energy_kwh'] = [0, 2, 4, 6, 9, 11, 13, 99, 199, 299]
        return frame

    def test_positive_import_with_zero_positive_null_and_absent_pv(self) -> None:
        """Import plus supplied PV is total; absent PV remains unknown without fan-out."""
        source = imported_frame(pd.date_range('2025-01-06 12:00', periods=4, freq='5min'), [1, 1, 1, 1])
        source.index = [42, 7, 99, 3]
        before = source.copy(deep=True)
        solar = write_solar_reference(self.root / 'solar.csv', source['timestamp'].iloc[:3].tolist(), [0.0, 0.25, None])
        result = add_imported_total_and_export_columns(source, solar, holidays_csv=self.holidays)
        self.assertEqual(len(result), 4)
        assert_allclose(result['total_consumption_kwh'].iloc[:2].astype(float), [1.0, 1.25], rtol=1e-10, atol=1e-9)
        self.assertTrue(result['total_consumption_kwh'].iloc[2:].isna().all())
        assert_allclose(result['exported_energy_kwh'].astype(float), [0.0] * 4, rtol=1e-10, atol=1e-9)
        assert_allclose(result['self_consumed_solar_kwh'].iloc[:2].astype(float), [0.0, 0.25], rtol=1e-10, atol=1e-9)
        self.assertTrue(result['self_consumed_solar_kwh'].iloc[2:].isna().all())
        self.assertEqual(result['export_mode'].tolist(), ['assume_no_export'] * 4)
        self.assertFalse(result['timestamp'].duplicated().any())
        assert_frame_equal(source, before)

    def test_weekday_daytype_and_global_fallbacks_use_literal_medians(self) -> None:
        """Independently sorted proxy values select 4, 7 and 11 kWh at the three levels."""
        training = self.training_reference()
        before = training.copy(deep=True)
        profile = _build_total_consumption_profile(training, min_samples=3, holidays_csv=self.holidays)
        targets = pd.DataFrame(
            {
                'timestamp': pd.to_datetime(
                    ['2025-02-03 12:00', '2025-02-05 12:00', '2025-02-09 12:00', '2025-02-08 15:00']
                )
            }
        )
        result = _estimate_total_from_profile(targets, profile, self.holidays)
        assert_allclose(result, [4.0, 7.0, 11.0, 11.0], rtol=1e-10, atol=1e-9)
        self.assertEqual(result.index.tolist(), targets.index.tolist())
        assert_frame_equal(training, before)

    def test_zero_import_bounds_total_by_pv_and_conserves_solar_energy(self) -> None:
        """With estimate 3, PV 0/2/10 yields self-consumption 0/2/3 and export 0/0/7."""
        source = imported_frame(
            ['2025-01-01 12:00', '2025-01-02 12:00', '2025-01-03 12:00', '2025-01-13 12:00'], [0, 0, 0, 1]
        )
        result = self.enrich(source, [0, 2, 10, 2], min_samples=1)
        zeros = result.loc[result['imported_energy_kwh'].eq(0)]
        assert_allclose(zeros['total_consumption_kwh'].astype(float), [0, 2, 3], rtol=1e-10, atol=1e-9)
        assert_allclose(zeros['self_consumed_solar_kwh'].astype(float), [0, 2, 3], rtol=1e-10, atol=1e-9)
        assert_allclose(zeros['exported_energy_kwh'].astype(float), [0, 0, 7], rtol=1e-10, atol=1e-9)
        assert_allclose(
            zeros['self_consumed_solar_kwh'].astype(float) + zeros['exported_energy_kwh'].astype(float),
            [0, 2, 10],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertTrue(zeros['exported_energy_kwh'].astype(float).ge(0).all())

    def test_nondefault_reference_indices_preserve_each_estimate_and_original_labels(self) -> None:
        """Profile fallback must associate 4/7/11 kWh with the supplied non-default row labels."""
        profile = _build_total_consumption_profile(self.training_reference(), min_samples=3, holidays_csv=self.holidays)
        reference = pd.DataFrame(
            {'timestamp': pd.to_datetime(['2025-02-03 12:00', '2025-02-05 12:00', '2025-02-09 12:00'])},
            index=[42, 7, 99],
        )
        before = reference.copy(deep=True)
        result = _estimate_total_from_profile(reference, profile, self.holidays)
        assert_allclose(result, [4, 7, 11], rtol=1e-10, atol=1e-9)
        self.assertEqual(result.index.tolist(), [42, 7, 99])
        assert_frame_equal(reference, before)


if __name__ == '__main__':
    unittest.main()
