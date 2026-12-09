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

"""Unknown energy is distinct from measured zero."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations.base_tables.main import build_gold_base_tables
from src.gold_transformations.domain_tables.device_statistics.usage_patterns import (
    _build_gold_consumption_rolling_n_days,
)
from src.silver_transformations.single_consumers.main import run_single_consumers_pipeline
from support import labels as display
from support.consumer_fixtures import DEVICES, write_ds
from support.domain_fixtures import rolling_rows
from support.gold_fixtures import DEVICE_SPECS, gold_test_paths, write_main
from support.isolation import tree_snapshot


class UnknownGoldEnergyTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-unknown-energy-'))).resolve()
        stack.enter_context(gold_test_paths(self.root))

    def test_unknown_rolling_window_is_not_zero_and_sparse_record_window_is_unchanged(self) -> None:
        """Two-record rolling sums preserve unknowns, observed zeros and the original dates."""
        dates = pd.to_datetime(['2025-01-01', '2025-02-15', '2025-03-01', '2025-04-15', '2025-05-01', '2025-06-15'])
        source = pd.concat(
            [
                rolling_rows(dates, display.EV_CHARGER, [np.nan, np.nan, 0, 2, np.nan, np.nan]),
                rolling_rows(dates, display.SITE_TOTAL, [10] * 6),
            ],
            ignore_index=True,
        )
        before = source.copy(deep=True)
        result = _build_gold_consumption_rolling_n_days(source, n_days=2)
        ev = result.loc[result['device'].eq(display.EV_CHARGER)]
        assert_allclose(ev['rolling30_kwh'], [np.nan, np.nan, 0, 2, 2, np.nan], equal_nan=True, rtol=1e-10, atol=1e-9)
        assert_allclose(
            ev['rolling30_share_of_total'], [np.nan, np.nan, 0, 0.1, 0.1, np.nan], equal_nan=True, rtol=1e-10, atol=1e-9
        )
        self.assertEqual(ev['date'].tolist(), list(dates))
        assert_frame_equal(source, before)

    def test_e2e_real_device_files_keep_a_wholly_missing_day_unknown_in_saved_gold(self) -> None:
        """Silver and Gold outputs distinguish a completely missing day from measured zero."""
        bronze, silver = self.root / 'bronze', self.root / 'silver/single_consumers'
        times = pd.DatetimeIndex(
            [
                *pd.date_range('2025-02-03T00:00:30Z', periods=10, freq='30s'),
                *pd.date_range('2025-02-05T00:00:30Z', periods=10, freq='30s'),
            ]
        )
        for device in DEVICES:
            (bronze / device / 'emonio_data').mkdir(parents=True)
            write_ds(
                bronze / device / 'platform_data/invented.csv',
                times,
                **{'root.egy_watt': [600] * 10 + [0] * 10, 'root.egy_watt_a': 0, 'root.egy_watt_b': 0},
            )
        raw_before = tree_snapshot(bronze)
        run_single_consumers_pipeline(str(bronze), str(silver))
        first = pd.read_csv(silver / 'ev_charger/datasets/ev_charger_consumption_5min.csv')
        write_main(self.root, first['time_local'].tolist(), power=12, energy=1)
        silver_before = tree_snapshot(self.root / 'silver')
        build_gold_base_tables()
        daily = pd.read_csv(self.root / 'gold/base_tables/gold_consumption_daily.csv', parse_dates=['date'])
        plain = pd.read_csv(
            self.root / 'gold/base_tables/plain_consumption/gold_plain_device_consumption_daily.csv',
            parse_dates=['time_local'],
        )
        for _, label, _ in DEVICE_SPECS:
            with self.subTest(device=label):
                rows = daily.loc[daily['device'].eq(label)].set_index('date')
                self.assertTrue(pd.isna(rows.loc['2025-02-04', 'daily_kwh']))
                self.assertEqual(rows.loc['2025-02-04', 'n_samples'], 0)
                assert_allclose(
                    rows.loc[pd.to_datetime(['2025-02-03', '2025-02-05']), 'daily_kwh'],
                    [0.05, 0],
                    rtol=1e-10,
                    atol=1e-9,
                )
                unknown = plain.loc[
                    plain['device'].eq(label) & plain['time_local'].dt.date.eq(pd.Timestamp('2025-02-04').date())
                ]
                self.assertEqual(len(unknown), 1)
                self.assertTrue(unknown['energy_kwh'].isna().all())
        gold_before = tree_snapshot(self.root / 'gold')
        build_gold_base_tables()
        self.assertEqual(tree_snapshot(self.root / 'gold'), gold_before)
        self.assertEqual(tree_snapshot(self.root / 'silver'), silver_before)
        self.assertEqual(tree_snapshot(bronze), raw_before)


if __name__ == '__main__':
    unittest.main()
