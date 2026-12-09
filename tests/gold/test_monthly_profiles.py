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

"""Monthly profile coverage, weighting and energy shares."""

import csv
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations.profile_tables.main import build_gold_profile_tables
from src.gold_transformations.profile_tables.standard_profiles import _build_gold_profile_classic_month_from_daily
from support import labels as display
from support.contract_manifest import GOLD_MANIFEST
from support.gold_fixtures import gold_test_paths, write_gold_smoke
from support.isolation import tree_snapshot


class MonthSupportTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-month-support-')))
        stack.enter_context(gold_test_paths(self.root))

    def test_one_unknown_month_invalidates_device_total_and_shares_only_in_its_season(self) -> None:
        """Missing heat-pump data leaves the combined device total unknown while known EV and site totals remain available."""
        source = pd.DataFrame(
            [
                [display.EV_CHARGER, display.WINTER, 0, 20],
                [display.EV_CHARGER, display.WINTER, 5, 4],
                [display.HEAT_PUMP, display.WINTER, 0, 40],
                [display.COMPRESSOR, display.WINTER, 0, 0],
                [display.COMPRESSOR, display.WINTER, 5, 0],
                [display.SITE_TOTAL, display.WINTER, 0, 100],
                [display.SITE_TOTAL, display.WINTER, 5, 50],
                [display.ALL_RESIDUE, display.WINTER, 0, 40],
                [display.EV_CHARGER, display.SUMMER, 0, 1],
                [display.EV_CHARGER, display.SUMMER, 5, 1],
                [display.HEAT_PUMP, display.SUMMER, 0, 2],
                [display.HEAT_PUMP, display.SUMMER, 5, 2],
            ],
            columns=['device', 'season', 'weekday', 'avg_daily_energy_kwh'],
        )
        before = source.copy(deep=True)
        result = _build_gold_profile_classic_month_from_daily(source, month_days=28)
        winter = result.loc[result['season'].eq(display.WINTER)].set_index('device')
        self.assertEqual(winter.loc[display.EV_CHARGER, 'profile_month_kwh'], 432)
        self.assertEqual(winter.loc[display.COMPRESSOR, 'profile_month_kwh'], 0)
        self.assertEqual(winter.loc[display.SITE_TOTAL, 'profile_month_kwh'], 2400)
        self.assertTrue(pd.isna(winter.loc[display.HEAT_PUMP, 'profile_month_kwh']))
        self.assertTrue(winter['devices_total_profile_month_kwh'].isna().all())
        self.assertTrue(winter['device_share_of_devices_month_pct'].isna().all())
        summer = result.loc[result['season'].eq(display.SUMMER)].set_index('device')
        self.assertEqual(summer['profile_month_kwh'].tolist(), [28, 56])
        assert_allclose(summer['devices_total_profile_month_kwh'].astype(float), [84, 84], rtol=1e-10, atol=1e-9)
        assert_allclose(
            summer['device_share_of_devices_month_pct'].astype(float), [1 / 3, 2 / 3], rtol=1e-10, atol=1e-9
        )
        assert_frame_equal(source, before)

    def test_real_profile_runner_filters_weekend_quality_and_persists_unknown_months(self) -> None:
        """Real sparse-quality Silver input yields five schemas, missing estimates and exact replay."""
        write_gold_smoke(self.root)
        for resolution in ['5min', '15min']:
            path = self.root / f'silver/single_consumers/ev_charger/datasets/ev_charger_consumption_{resolution}.csv'
            frame = pd.read_csv(path)
            frame.loc[pd.to_datetime(frame['time_local']).dt.weekday.ge(5), 'has_incomplete_input'] = True
            frame.to_csv(path, index=False)
        sources = {name: tree_snapshot(self.root / name) for name in ['silver', 'lookup']}
        build_gold_profile_tables()
        folder = self.root / 'gold/profile_tables'
        expected = {p for p in GOLD_MANIFEST if p.startswith('profile_tables/')}
        self.assertEqual({p.relative_to(self.root / 'gold').as_posix() for p in folder.glob('*.csv')}, expected)
        for path in expected:
            self.assertEqual(tuple(pd.read_csv(self.root / 'gold' / path)), GOLD_MANIFEST[path][0])
        path = folder / 'gold_profile_classic_month.csv'
        month = pd.read_csv(path).set_index('device')
        self.assertEqual(len(month), 8)
        self.assertAlmostEqual(month.loc[display.EV_CHARGER, 'avg_workday_daily_energy_kwh'], 0.06)
        self.assertTrue(pd.isna(month.loc[display.EV_CHARGER, 'avg_weekend_daily_energy_kwh']))
        self.assertTrue(pd.isna(month.loc[display.EV_CHARGER, 'profile_month_kwh']))
        assert_allclose(
            month.loc[[display.HEAT_PUMP, display.COMPRESSOR, display.SITE_TOTAL], 'profile_month_kwh'],
            [3.652425, 5.4786375, 18.262125],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertTrue(
            month.loc[
                [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR],
                ['devices_total_profile_month_kwh', 'device_share_of_devices_month_pct'],
            ]
            .isna()
            .all()
            .all()
        )
        with path.open(newline='') as handle:
            ev = next(row for row in csv.DictReader(handle) if row['device'] == display.EV_CHARGER)
        for column in [
            'avg_weekend_daily_energy_kwh',
            'profile_month_kwh',
            'avg_month_daily_energy_kwh',
            'devices_total_profile_month_kwh',
            'device_share_of_devices_month_pct',
        ]:
            self.assertEqual(ev[column], '')
        before = tree_snapshot(folder)
        build_gold_profile_tables()
        self.assertEqual(tree_snapshot(folder), before)
        self.assertEqual({name: tree_snapshot(self.root / name) for name in sources}, sources)


class ZeroProfileShareTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-zero-month-')))
        stack.enter_context(gold_test_paths(self.root))

    def test_complete_zero_weekday_weekend_means_keep_zero_month_and_missing_shares(self) -> None:
        """Three devices at zero give a zero monthly total and undefined shares."""
        source = pd.DataFrame(
            [
                {'device': label, 'season': display.WINTER, 'weekday': day, 'avg_daily_energy_kwh': 0.0}
                for label in [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR]
                for day in [0, 5]
            ]
        )
        before = source.copy(deep=True)
        result = _build_gold_profile_classic_month_from_daily(source, month_days=28)
        self.assertEqual(len(result), 3)
        self.assertEqual(tuple(result), GOLD_MANIFEST['profile_tables/gold_profile_classic_month.csv'][0])
        for column in [
            'avg_workday_daily_energy_kwh',
            'avg_weekend_daily_energy_kwh',
            'profile_month_kwh',
            'avg_month_daily_energy_kwh',
            'devices_total_profile_month_kwh',
        ]:
            self.assertTrue(result[column].eq(0).all(), column)
        self.assertTrue(result['device_share_of_devices_month_pct'].isna().all())
        self.assertTrue(result[['month_days', 'workday_days', 'weekend_days']].eq([28, 20, 8]).all().all())
        assert_frame_equal(source, before)


if __name__ == '__main__':
    unittest.main()
